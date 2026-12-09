// app.js —— “课堂思政内容挖掘工具”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，右上角一键切换中文）；
// 2. 页面：挖掘工作台（实体高亮 / 时间线 / 主题聚类 / 教学案例）、历史、设置、管理端；
// 3. 数据流：载入或粘贴文档 → /api/engine/analyze 得到实体/关系/时间线/聚类 → /api/engine/case 生成案例；
// 4. 图表用 UI 自带的 SVG 工具（散点、柱状、环形），实体高亮由后端给的字符区间在本地拼 HTML。

(function () {                                                                   // IIFE：隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 需要的 Vue API

    // ---------------------------------------------------------------- 配色与字典
    const CLUSTER_COLORS = ["#e11d48", "#f59e0b", "#7c5cff", "#22d3a6", "#3b82f6"]; // 主题簇配色

    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navWorkbench: "Mining",
            navMine: "Mine a document",
            navHistory: "Case archive",  // 学生端导航
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            navSettings: "Settings",  // 管理端
            mineTitle: "Mine a document",
            mineSub: "Paste a text (or load the built-in history of Chinese computing). The tool extracts people, institutions, events, years and achievements, links them, clusters the topics and drafts a 45-minute civic-education case.",  // 页面说明
            docTitle: "Document title",
            docText: "Document text",
            loadSample: "Load sample document",  // 输入区
            analyze: "Extract knowledge",
            analyzing: "Extracting…",
            clear: "Clear",
            privacy: "Fully offline: rule-based NER, TF-IDF, K-Means and TextRank run locally.",  // 按钮
            chars: "characters",
            sentences: "sentences",
            persons: "People",
            orgs: "Institutions",
            events: "Events",
            years: "Years",
            achievements: "Achievements",
            relations: "Relations",  // 统计
            emptyTitle: "No document mined yet",
            emptyHint: "Load the built-in sample (about 1 100 characters) or paste your own text (at least 100 characters).",  // 空状态
            step1: "Paste a document",
            step2: "Inspect entities and the timeline",
            step3: "Generate a teaching case",  // 三步
            tabEntities: "Entities",
            tabTimeline: "Timeline",
            tabTopics: "Topics",
            tabCase: "Teaching case",  // 标签页
            docView: "Document with entity highlights",
            legend: "Legend",
            filters: "Filter by type",
            all: "All",  // 高亮
            entityTable: "Entity table",
            name: "Name",
            type: "Type",
            count: "Mentions",
            firstSentence: "First sentence",
            description: "Description",
            evidence: "Evidence",  // 表格
            relationsTitle: "Relations",
            relation: "Relation",
            source: "Source",
            target: "Target",
            sentenceNo: "Sentence",  // 关系
            noEntities: "No entity recognised. Try the built-in sample.",  // 空
            timelineTitle: "Timeline",
            timelineSub: "Years are extracted with a regular expression; each entry is a full sentence.",  // 时间线
            noTimeline: "No years found in the document.",  // 空
            topicsTitle: "Topic clustering",
            topicsSub: "TF-IDF features → K-Means (k=4) → PCA projection. Points are sentences, coloured by cluster.",  // 聚类
            cluster: "Cluster",
            topTerms: "Top terms",
            members: "Sentences",
            explained: "PCA explained variance",
            inertia: "Inertia",  // 聚类字段
            keywords: "Keywords",
            noTopics: "Not enough sentences to cluster.",  // 关键词
            caseTitle: "45-minute civic-education case",
            caseSub: "Generated from the mined entities, timeline and value mapping. Every claim carries a sentence number.",  // 案例
            duration: "Duration (minutes)",
            generateCase: "Generate case",
            generatingCase: "Drafting…",  // 案例按钮
            objectives: "Teaching objectives",
            opening: "Opening (5 min)",
            stories: "People stories",  // 案例小节
            knowledge: "Technical knowledge points",
            values: "Value mapping",
            discussion: "Discussion questions",  // 案例小节
            homework: "Homework",
            blackboard: "Blackboard design",
            plan: "Time plan",
            sources: "Key sentences",  // 案例小节
            knowledgeObj: "Knowledge",
            skillObj: "Skill",
            valueObj: "Value",  // 目标类型
            exportZh: "Export Chinese Markdown",
            exportEn: "Export English Markdown",
            copied: "Copied",  // 导出
            noCase: "Generate the case to see objectives, stories, value mapping and the board plan.",  // 空
            historyTitle: "Case archive",
            historySub: "Every generated case is stored for this account.",  // 历史
            noHistory: "No saved case yet.",
            open: "Open",
            delete: "Delete",
            deleted: "Deleted",  // 历史操作
            savedCase: "Saved case",
            minutes: "min",  // 其它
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
            about: "About this build",  // 方法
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
            authTitle: "Mine history for the people and moments that inspire.",
            authSub: "Turn a plain history text into an evidence-backed civic-education case: entities, timeline, topics and a 45-minute lesson plan.",  // 登录页
            authPoint1: "Rule-based NER over people, institutions, events, years and achievements",
            authPoint2: "TF-IDF + K-Means topic map with a PCA scatter",
            authPoint3: "Template NLG that cites sentence numbers",  // 卖点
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
            signOut: "Sign out",  // 页脚
            welcomeUser: "Signed in as",
            createdAt: "Created",
            guestNote: "Sign in to save cases",  // 其它
            needText: "Please paste at least 100 characters.",
            entityCount: "entities",  // 校验
            typeAll: "All types",
            score: "Relevance",  // 过滤与相关度
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navWorkbench: "挖掘",
            navMine: "文档挖掘",
            navHistory: "案例归档",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            navSettings: "设置",
            mineTitle: "文档挖掘",
            mineSub: "粘贴一段文本（或载入内置的中国计算机发展史）。工具会抽取人物、机构、事件、年份与成果，建立关系与时间线，做主题聚类，并生成一节 45 分钟课程思政案例。",
            docTitle: "文档标题",
            docText: "文档正文",
            loadSample: "载入示例文档",
            analyze: "开始挖掘",
            analyzing: "挖掘中…",
            clear: "清空",
            privacy: "全程离线：规则 NER、TF-IDF、K-Means、TextRank 均在本机运行。",
            chars: "字符",
            sentences: "句",
            persons: "人物",
            orgs: "机构",
            events: "事件",
            years: "年份",
            achievements: "成果",
            relations: "关系",
            emptyTitle: "还没有挖掘结果",
            emptyHint: "载入内置示例（约 1100 字），或粘贴你自己的文本（至少 100 字符）。",
            step1: "粘贴文档",
            step2: "查看实体与时间线",
            step3: "生成教学案例",
            tabEntities: "实体",
            tabTimeline: "时间线",
            tabTopics: "主题聚类",
            tabCase: "教学案例",
            docView: "实体高亮文档",
            legend: "图例",
            filters: "按类型过滤",
            all: "全部",
            entityTable: "实体表",
            name: "名称",
            type: "类型",
            count: "出现次数",
            firstSentence: "首次出现句",
            description: "说明",
            evidence: "原文证据",
            relationsTitle: "关系抽取",
            relation: "关系",
            source: "起点",
            target: "终点",
            sentenceNo: "句子",
            noEntities: "没有识别到实体。可以试试内置示例。",
            timelineTitle: "时间线",
            timelineSub: "年份由正则抽取；每条记录都是一句完整原文。",
            noTimeline: "文档中没有识别到年份。",
            topicsTitle: "主题聚类",
            topicsSub: "TF-IDF 特征 → K-Means（k=4）→ PCA 投影。每个点是一句，颜色表示所属簇。",
            cluster: "簇",
            topTerms: "主题词",
            members: "句子",
            explained: "PCA 解释方差",
            inertia: "惯性",
            keywords: "关键词",
            noTopics: "句子太少，无法聚类。",
            caseTitle: "45 分钟课程思政案例",
            caseSub: "由挖掘出的实体、时间线与价值映射生成；每条论断都带句子编号。",
            duration: "时长（分钟）",
            generateCase: "生成案例",
            generatingCase: "撰写中…",
            objectives: "教学目标",
            opening: "背景导入（5 分钟）",
            stories: "人物故事",
            knowledge: "技术知识点",
            values: "价值映射",
            discussion: "课堂讨论题",
            homework: "课后作业",
            blackboard: "板书设计",
            plan: "时间分配",
            sources: "关键句",
            knowledgeObj: "知识",
            skillObj: "能力",
            valueObj: "价值",
            exportZh: "导出中文 Markdown",
            exportEn: "导出英文 Markdown",
            copied: "已复制",
            noCase: "生成案例后，这里会显示教学目标、人物故事、价值映射与板书设计。",
            historyTitle: "案例归档",
            historySub: "每次生成的案例都会保存在当前账号下。",
            noHistory: "还没有保存的案例。",
            open: "打开",
            delete: "删除",
            deleted: "已删除",
            savedCase: "已保存案例",
            minutes: "分钟",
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
            authTitle: "从历史中挖掘能打动人的时刻。",
            authSub: "把一段普通的历史文本变成有证据的思政案例：实体、时间线、主题与一节 45 分钟的课。",
            authPoint1: "规则 NER：人物 / 机构 / 事件 / 年份 / 成果",
            authPoint2: "TF-IDF + K-Means 主题图谱与 PCA 散点",
            authPoint3: "模板 NLG，每句结论都带句子编号",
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
            guestNote: "登录后可保存案例",
            needText: "请先粘贴至少 100 字符的文本。",
            entityCount: "个实体",
            typeAll: "全部类型",
            score: "相关度",
        },
    };                                                                             // 字典结束

    // 实体类型的显示顺序（与后端一致）。
    const TYPE_ORDER = ["person", "achievement", "event", "org", "year"];

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Civic Value Miner",
                name_zh: "课堂思政内容挖掘工具",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17834,
                version: "1.0.0",
                accent: "#e11d48",
                accent2: "#f59e0b"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 用户
            const page = ref("mine");                                                   // 当前页面
            const authMode = ref("login");                                              // 登录/注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证忙碌

            // ---------------- 挖掘状态
            const docTitle = ref("");                                                   // 文档标题
            const docText = ref("");                                                    // 文档正文
            const sampleBusy = ref(false);                                              // 示例加载中
            const busy = ref(false);                                                    // 挖掘中
            const report = ref(null);                                                   // 分析结果
            const digest = ref("");                                                     // 文本指纹
            const tab = ref("entities");                                                // 结果标签页
            const typeFilter = ref("all");                                              // 实体类型过滤
            const focusEntity = ref("");                                                // 当前聚焦实体

            // ---------------- 案例状态
            const caseDuration = ref(45);                                               // 案例时长
            const caseBusy = ref(false);                                                // 生成中
            const caseData = ref(null);                                                 // 案例

            // ---------------- 历史 / 管理
            const cases = ref([]);                                                      // 案例归档
            const viewing = ref(null);                                                  // 正在查看的归档案例
            const users = ref([]);                                                      // 用户
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                   // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;           // 回退英文
            };
            const localText = function (en, zh) {                                        // 二选一
                return lang.value === "zh" ? (zh || en) : (en || zh);                      // 按语言
            };
            const isAdmin = computed(function () {                                       // 管理员
                return !!user.value && user.value.role === "admin";                         // 布尔
            });
            const pageTitle = computed(function () {                                     // 顶栏标题
                const map = {
                    mine: "mineTitle", history: "historyTitle", settings: "settingsTitle",  // 学生端
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };        // 管理端
                return t(map[page.value] || "mineTitle");                                             // 返回
            });
            const navGroups = computed(function () {                                     // 侧边栏
                const groups = [{
                    label: t("navWorkbench"), items: [                        // 学生端
                        {id: "mine", icon: "◈", key: "navMine"},                                // 挖掘
                        {id: "history", icon: "◷", key: "navHistory"},                          // 归档
                    ]
                }];
                if (isAdmin.value) {                                                        // 管理员
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                             // 返回
            });
            const typeNames = computed(function () {                                     // 类型显示名映射
                const out = {};                                                            // 结果
                (report.value ? report.value.type_summary : []).forEach(function (x) {       // 遍历类型汇总
                    out[x.id] = lang.value === "zh" ? x.zh : x.en;                            // 记录
                });
                return out;                                                                // 返回
            });
            const filteredEntities = computed(function () {                              // 过滤后的实体表
                if (!report.value) {
                    return [];
                }                                           // 无结果
                const list = report.value.entities;                                          // 全部实体
                if (typeFilter.value === "all") {
                    return list;
                }                             // 不过滤
                return list.filter(function (e) {
                    return e.type === typeFilter.value;
                });     // 按类型
            });
            const scatterSvg = computed(function () {                                     // 聚类散点图
                if (!report.value || !report.value.topics.points.length) {
                    return "";
                }       // 空
                const pts = report.value.topics.points.map(function (p) {                     // 转成 UI.scatter 需要的点
                    return {
                        x: p.x, y: p.y, r: 5, color: CLUSTER_COLORS[p.cluster % CLUSTER_COLORS.length],
                        label: (lang.value === 'zh' ? '第' : 'S') + p.i + ": " + p.text
                    };   // 标签就是句子摘要
                });
                return UI.scatter(pts, {width: 640, height: 300});                          // 画散点
            });
            const entityBars = computed(function () {                                       // 实体类型柱状图
                if (!report.value) {
                    return "";
                }                                              // 空
                const items = report.value.type_summary.map(function (x) {                      // 转数据
                    return {label: lang.value === 'zh' ? x.zh : x.en, value: x.count};           // 标签与数量
                });
                return UI.barChart(items, {width: 620, height: 190});                          // 画柱状图
            });
            const highlightHtml = computed(function () {                                      // 实体高亮 HTML
                if (!report.value) {
                    return "";
                }                                                // 空
                const text = report.value.text || "";                                             // 原文
                const hs = report.value.highlights.slice().sort(function (a, b) {
                    return a.start - b.start;
                });  // 按位置排序
                let out = "";                                                                     // 输出
                let pos = 0;                                                                      // 当前位置
                hs.forEach(function (h) {                                                         // 遍历高亮
                    if (h.start < pos || h.end > text.length) {
                        return;
                    }                            // 跳过重叠/越界
                    out += UI.escape(text.slice(pos, h.start));                                      // 普通文本
                    out += '<mark class="ent ' + h.type + '" data-name="' + UI.escape(h.name) + '">' +
                        UI.escape(text.slice(h.start, h.end)) + "</mark>";                        // 高亮标记
                    pos = h.end;                                                                     // 前进
                });
                out += UI.escape(text.slice(pos));                                                  // 剩余文本
                return out.replace(/\n/g, "<br>");                                                  // 保留换行
            });

            // ---------------- 通用方法
            function toggleLang() {                                                              // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                                     // 取反
                UI.setLang(lang.value);                                                             // 记住
                document.documentElement.setAttribute("lang", lang.value);                           // 更新 html
            }

            function toggleTheme() {                                                              // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                             // 取反
                UI.setTheme(theme.value);                                                             // 应用
            }

            function go(target) {                                                                  // 页面跳转
                page.value = target;                                                                 // 设置
                if (target === "history") {
                    loadCases();
                }                                            // 归档
                if (target === "users") {
                    loadUsers();
                }                                              // 用户
                if (target === "audit") {
                    loadAudit();
                }                                              // 审计
                if (target === "stats") {
                    loadStats();
                }                                              // 统计
                window.scrollTo({top: 0, behavior: "smooth"});                                       // 回顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                                   // 头像首字母
            function typeLabel(id) {                                                                // 类型名
                return (typeNames.value && typeNames.value[id]) || id;                                 // 回退
            }

            function clusterColor(id) {
                return CLUSTER_COLORS[id % CLUSTER_COLORS.length];
            }          // 簇颜色
            function onMarkClick(event) {                                                            // 点击高亮词
                const el = event.target.closest ? event.target.closest("mark.ent") : null;             // 找最近的 mark
                if (!el) {
                    return;
                }                                                                   // 没点中
                focusEntity.value = el.getAttribute("data-name") || "";                                 // 记录实体名
                typeFilter.value = "all";                                                               // 取消过滤，便于看到该实体
                tab.value = "entities";                                                                 // 切到实体页
                UI.toast(focusEntity.value, "ok");                                                       // 提示
            }

            // ---------------- 认证
            async function submitAuth() {                                                             // 登录/注册
                if (!authForm.username.trim() || authForm.password.length < 6) {                         // 校验
                    UI.toast("username required, password >= 6 chars", "warn");                            // 提示
                    return;                                                                                // 中断
                }
                authBusy.value = true;                                                                    // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";     // 接口
                    const body = authMode.value === "login"
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };
                    const data = await UI.post(path, body);                                                 // 请求
                    UI.setToken(data.token);                                                                // 保存令牌
                    user.value = data.user;                                                                 // 保存用户
                    page.value = "mine";                                                                    // 进入挖掘
                    UI.toast(t("welcomeBack"), "ok");                                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                                           // 错误
                } finally {
                    authBusy.value = false;                                                                 // 解除
                }
            }

            async function logout() {                                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                                          // 清令牌
                user.value = null;                                                                        // 清用户
                report.value = null;
                caseData.value = null;                                                // 清结果
                page.value = "mine";                                                                       // 回挖掘
            }

            function handleUnauthorized() {                                                              // 401
                user.value = null;                                                                         // 回登录
                UI.toast("Session expired, please sign in again", "warn");                                 // 提示
            }

            // ---------------- 文档与挖掘
            async function loadSample() {                                                                // 载入示例
                sampleBusy.value = true;                                                                    // 忙碌
                try {
                    const data = await UI.get("/api/engine/document/sample");                                 // 请求
                    docTitle.value = data.title;                                                              // 标题
                    docText.value = data.text;                                                                // 正文
                    UI.toast(data.chars + " " + t("chars"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                                              // 错误
                } finally {
                    sampleBusy.value = false;                                                                  // 解除
                }
            }

            function clearAll() {                                                                          // 清空
                docTitle.value = "";
                docText.value = "";                                                      // 清输入
                report.value = null;
                caseData.value = null;
                digest.value = "";                                // 清结果
                focusEntity.value = "";                                                                       // 清聚焦
            }

            async function analyze() {                                                                      // 执行挖掘
                if (docText.value.trim().length < 100) {                                                      // 校验
                    UI.toast(t("needText"), "warn");                                                            // 提示
                    return;                                                                                     // 中断
                }
                busy.value = true;                                                                            // 忙碌
                caseData.value = null;                                                                         // 旧案例作废
                try {
                    const data = await UI.post("/api/engine/analyze", {text: docText.value, title: docTitle.value});  // 请求
                    report.value = data;                                                                          // 保存
                    digest.value = data.digest || "";                                                              // 指纹
                    tab.value = "entities";                                                                         // 回到实体页
                    typeFilter.value = "all";                                                                        // 清过滤
                    UI.toast(data.entities.length + " " + t("entityCount"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                                                     // 错误
                } finally {
                    busy.value = false;                                                                                // 解除
                }
            }

            // ---------------- 案例
            async function generateCase() {                                                                        // 生成案例
                if (!report.value) {
                    UI.toast(t("emptyHint"), "warn");
                    return;
                }                                     // 需要先挖掘
                caseBusy.value = true;                                                                               // 忙碌
                try {
                    const data = await UI.post("/api/engine/case", {                                                     // 请求
                        digest: digest.value, text: docText.value, title: docTitle.value, duration: caseDuration.value,     // 参数
                    });
                    caseData.value = data;                                                                                // 保存案例
                    tab.value = "case";                                                                                   // 切到案例页
                    UI.toast(t("caseTitle"), "ok");                                                                        // 提示
                    await loadCases();                                                                                     // 刷新归档
                } catch (e) {
                    UI.toast(e.message, "error");                                                                           // 错误
                } finally {
                    caseBusy.value = false;                                                                                  // 解除
                }
            }

            function exportCase(which) {                                                                                // 导出 Markdown
                if (!caseData.value) {
                    return;
                }                                                                          // 无案例
                const content = which === "zh" ? caseData.value.md_zh : caseData.value.md_en;                              // 选语言
                if (!content) {
                    return;
                }                                                                                  // 无内容
                UI.download("civic-case-" + which + ".md", content, "text/markdown");                                      // 下载
                UI.toast(t("exportZh"), "ok");                                                                             // 提示
            }

            function caseValueLabel(v) {
                return lang.value === "zh" ? v.zh : v.en;
            }                                      // 价值点显示
            function boardText() {                                                                                        // 板书纯文本（在 JS 里拼换行，避免模板里出现转义）
                if (!caseData.value) {
                    return "";
                }                                                                          // 无案例
                const rows = lang.value === "zh" ? caseData.value.blackboard.zh : caseData.value.blackboard.en;               // 选择语言
                return (rows || []).join("\n");                                                                               // 用真实换行连接
            }

            function objectiveKind(o) {                                                                                   // 目标类型显示
                if (o.kind_en === "Knowledge") {
                    return t("knowledgeObj");
                }                                                // 知识
                if (o.kind_en === "Skill") {
                    return t("skillObj");
                }                                                         // 能力
                return t("valueObj");                                                                                        // 价值
            }

            // ---------------- 归档
            async function loadCases() {                                                                                    // 加载归档
                try {
                    const data = await UI.get("/api/engine/cases");                                                             // 请求
                    cases.value = data.items || [];                                                                              // 保存
                } catch (e) { /* 忽略 */
                }
            }

            function openCase(item) {                                                                                        // 查看归档
                viewing.value = item;                                                                                          // 记录（模板里用弹窗展示）
                UI.modal({                                                                                                     // 弹窗
                    title: item.title || t("savedCase"),                                                                          // 标题
                    wide: true,                                                                                                    // 宽版
                    html: '<div class="tiny faint mb-8">' + UI.escape(item.created_at) + " · " + item.duration + " " + t("minutes") + "</div>" +
                        '<pre class="md-preview">' + UI.escape(item.md_zh || "") + "</pre>",                                     // 正文
                    actions: [
                        {
                            id: "download", label: t("exportZh"), kind: "primary",                                                    // 下载
                            onClick: function () {
                                UI.download("civic-case-zh.md", item.md_zh || "", "text/markdown");
                            },              // 直接下载
                        },
                        {id: "close", label: t("open"), kind: "ghost"},                                                            // 关闭
                    ],
                });
            }

            async function deleteCase(item) {                                                                                  // 删除归档
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");                                     // 确认
                if (!ok) {
                    return;
                }                                                                                              // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                                                        // 删除
                    cases.value = cases.value.filter(function (c) {
                        return c.id !== item.id;
                    });                                     // 本地移除
                    UI.toast(t("deleted"), "ok");                                                                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                      // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                                                                    // 改密
                if (pwdForm.new_password.length < 6) {
                    UI.toast(t("newPassword"), "warn");
                    return;
                }                               // 校验
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                                                       // 请求
                    UI.setToken(data.token);                                                                                          // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                                                             // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                        // 错误
            }

            async function submitFeedback() {                                                                                     // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});                            // 请求
                    feedback.comment = "";                                                                                            // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                        // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                                                           // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                                                     // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                                                            // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                        // 错误
            }

            async function createUser() {                                                                                          // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};                                      // 暂存
                const id = await UI.modal({                                                                                          // 弹窗
                    title: t("createUser"),                                                                                             // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                                                              // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                                                              // 确认
                            onClick: function (box) {                                                                                       // 读取
                                payload.username = box.querySelector("#cu-name").value;                                                       // 用户名
                                payload.password = box.querySelector("#cu-pass").value;                                                       // 密码
                                payload.display_name = box.querySelector("#cu-display").value;                                                // 显示名
                                payload.role = box.querySelector("#cu-role").value;                                                           // 角色
                            },
                        },
                    ],
                });
                if (id !== "ok") {
                    return;
                }                                                                                          // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                                                         // 请求
                    UI.toast(t("userCreated"), "ok");                                                                                   // 提示
                    await loadUsers();                                                                                                  // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                         // 错误
            }

            async function toggleActive(u) {                                                                                        // 启用/停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});                                                   // 请求
                    await loadUsers();                                                                                                   // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                          // 错误
            }

            async function resetUserPassword(u) {                                                                                    // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                                                     // 输入
                if (!value) {
                    return;
                }                                                                                                 // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});                                            // 请求
                    UI.toast(t("saved"), "ok");                                                                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                           // 错误
            }

            async function deleteUser(u) {                                                                                            // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                                                        // 确认
                if (!ok) {
                    return;
                }                                                                                                    // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                                                             // 请求
                    await loadUsers();                                                                                                    // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                           // 错误
            }

            async function loadAudit() {                                                                                              // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                                                        // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                                             // 错误
            }

            async function exportAudit() {                                                                                            // 导出审计
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});           // 带令牌
                    const blob = await resp.blob();                                                                                        // 二进制
                    const url = URL.createObjectURL(blob);                                                                                 // 临时地址
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                              // 下载
                    URL.revokeObjectURL(url);                                                                                              // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                                           // 错误
            }

            async function loadStats() {                                                                                              // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                                                                  // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                                             // 错误
            }

            function actionBars() {                                                                                                   // 动作分布
                if (!stats.value) {
                    return "";
                }                                                                                        // 空
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });           // 转换
                return UI.barChart(items, {width: 640, height: 230});                                                                 // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                                                             // 挂载后
                UI.onUnauthorized = handleUnauthorized;                                                                                 // 401 回调
                UI.setTheme(theme.value);                                                                                               // 主题
                document.documentElement.setAttribute("lang", lang.value);                                                              // 语言
                try {
                    const m = await UI.get("/api/meta");                                                                                  // 元信息
                    meta.value = m;                                                                                                        // 保存
                    document.title = localText(m.name_en, m.name_zh);                                                                      // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#e11d48");                                          // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");                                       // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));                                       // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                                                                      // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                                              // 校验
                        user.value = me.user;                                                                                                  // 保存用户
                        await loadCases();                                                                                                     // 预取归档
                    } catch (e) {
                        UI.setToken("");
                    }                                                                                         // 失效清除
                }
            });

            function hexToSoft(hex) {                                                                                                    // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                                                                            // 匹配
                if (!m) {
                    return "rgba(225,29,72,0.14)";
                }                                                                                // 默认
                const n = parseInt(m[1], 16);                                                                                              // 数值
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                                                                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                                                                         // 返回
            }

            // ---------------- 暴露给模板
            return {
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,             // 基础
                docTitle, docText, sampleBusy, busy, report, digest, tab, typeFilter, focusEntity,          // 挖掘
                caseDuration, caseBusy, caseData,                                                          // 案例
                cases, viewing, users, userStats, audit, stats, pwdForm, feedback,                          // 其它数据
                isAdmin, pageTitle, navGroups, typeNames, filteredEntities, scatterSvg, entityBars,         // 计算属性
                highlightHtml, CLUSTER_COLORS,                                                              // 高亮与配色
                toggleLang, toggleTheme, go, initials, typeLabel, clusterColor, onMarkClick,                // 工具
                submitAuth, logout, loadSample, clearAll, analyze,                                          // 认证与挖掘
                generateCase, exportCase, caseValueLabel, objectiveKind, boardText,                          // 案例
                loadCases, openCase, deleteCase,                                                             // 归档
                updatePassword, submitFeedback,                                                              // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,                          // 用户管理
                loadAudit, exportAudit, loadStats, actionBars,                                                // 审计 / 统计
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">CV</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 04</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('entityTable') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('topicsSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('caseSub') }}</span></div></div>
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
      <div class="brand-mark">CV</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 04 · Civic Miner</div>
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
      <!-- ================= 挖掘工作台 ================= -->
      <section v-if="page === 'mine'" class="fade-in">
        <div class="page-head"><h2>{{ t('mineTitle') }}</h2><p>{{ t('mineSub') }}</p></div>

        <div class="card mb-16">
          <div class="card-head">
            <div class="card-title">{{ t('docText') }}</div>
            <div class="spacer"></div>
            <button class="btn sm ghost" @click="loadSample" :disabled="sampleBusy">{{ sampleBusy ? t('pleaseWait') : t('loadSample') }}</button>
          </div>
          <div class="field" style="margin-bottom:10px">
            <input class="input" v-model="docTitle" :placeholder="t('docTitle')" />
          </div>
          <textarea class="editor doc-editor" v-model="docText" spellcheck="false" :placeholder="t('emptyHint')"></textarea>
          <div class="editor-foot">
            <span>{{ docText.length }} {{ t('chars') }}</span>
            <span class="mono" v-if="report">{{ report.sentence_count }} {{ t('sentences') }} · {{ report.entities.length }} {{ t('entityCount') }}</span>
          </div>
          <div class="row wrap mt-8">
            <button class="btn primary" @click="analyze" :disabled="busy">{{ busy ? t('analyzing') : t('analyze') }}</button>
            <button class="btn ghost" @click="clearAll">{{ t('clear') }}</button>
            <span class="faint small">{{ t('privacy') }}</span>
          </div>
        </div>

        <div class="card" v-if="!report">
          <div class="empty">
            <div class="big">◈</div>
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
          <div class="stat-strip mb-16">
            <div class="stat-mini"><div class="k">{{ t('chars') }}</div><div class="v">{{ report.chars }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('sentences') }}</div><div class="v">{{ report.sentence_count }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('persons') }}</div><div class="v">{{ report.stats.persons }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('orgs') }}</div><div class="v">{{ report.stats.orgs }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('events') }}</div><div class="v">{{ report.stats.events }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('years') }}</div><div class="v">{{ report.stats.years }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('achievements') }}</div><div class="v">{{ report.stats.achievements }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('relations') }}</div><div class="v">{{ report.stats.relations }}</div></div>
            <div class="stat-mini"><div class="k">{{ t('values') }}</div><div class="v">{{ lang === 'zh' ? report.stats.top_value_zh : report.stats.top_value_en }}</div></div>
          </div>

          <div class="tabs">
            <button :class="{ on: tab === 'entities' }" @click="tab = 'entities'">{{ t('tabEntities') }}</button>
            <button :class="{ on: tab === 'timeline' }" @click="tab = 'timeline'">{{ t('tabTimeline') }}</button>
            <button :class="{ on: tab === 'topics' }" @click="tab = 'topics'">{{ t('tabTopics') }}</button>
            <button :class="{ on: tab === 'case' }" @click="tab = 'case'">{{ t('tabCase') }}</button>
          </div>

          <!-- ---------- 实体 ---------- -->
          <div v-if="tab === 'entities'" class="fade-in">
            <div class="grid side mb-16">
              <div class="card">
                <div class="between mb-8">
                  <div class="card-title">{{ t('docView') }}</div>
                  <span class="tiny faint">{{ report.entities.length }} {{ t('entityCount') }}</span>
                </div>
                <div class="legend mb-8">
                  <span v-for="x in report.type_summary" :key="x.id" class="legend-item">
                    <i :style="{ background: x.color }"></i>{{ lang === 'zh' ? x.zh : x.en }} {{ x.count }}
                  </span>
                </div>
                <div class="doc-view" @click="onMarkClick" v-html="highlightHtml"></div>
              </div>
              <div class="card">
                <div class="card-title mb-8">{{ t('filters') }}</div>
                <div class="seg" style="flex-wrap:wrap">
                  <button :class="{ on: typeFilter === 'all' }" @click="typeFilter = 'all'">{{ t('all') }}</button>
                  <button v-for="x in report.type_summary" :key="x.id" :class="{ on: typeFilter === x.id }" @click="typeFilter = x.id">{{ lang === 'zh' ? x.zh : x.en }}</button>
                </div>
                <div class="divider"></div>
                <div v-html="entityBars"></div>
                <div class="divider"></div>
                <div class="card-title mb-8">{{ t('keywords') }}</div>
                <div class="tag-list">
                  <span class="chip" v-for="k in report.keywords" :key="k.term" :class="{ accent: k.domain }">{{ k.term }} <b class="hl">{{ k.count }}</b></span>
                </div>
              </div>
            </div>

            <div class="card flush mb-16">
              <div class="between" style="padding:14px 16px">
                <div class="card-title">{{ t('entityTable') }}</div>
                <span class="chip">{{ filteredEntities.length }}</span>
              </div>
              <div class="empty small" v-if="!filteredEntities.length">{{ t('noEntities') }}</div>
              <table class="table" v-else>
                <thead><tr><th>{{ t('name') }}</th><th>{{ t('type') }}</th><th>{{ t('count') }}</th><th>{{ t('firstSentence') }}</th><th>{{ t('description') }}</th></tr></thead>
                <tbody>
                  <tr v-for="e in filteredEntities" :key="e.type + e.name" :class="{ focused: focusEntity === e.name }">
                    <td><div class="bold">{{ e.name }}</div><div class="tiny faint mono">{{ e.name_en }}</div></td>
                    <td><span class="chip" :class="'t-' + e.type">{{ typeLabel(e.type) }}</span></td>
                    <td class="mono">{{ e.count }}</td>
                    <td class="small">{{ e.sentences.length ? 'S' + e.sentences[0] : '—' }}</td>
                    <td class="small muted">{{ lang === 'zh' ? e.desc_zh : e.desc_en }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="card flush">
              <div class="between" style="padding:14px 16px">
                <div class="card-title">{{ t('relationsTitle') }}</div>
                <span class="chip">{{ report.relations.length }}</span>
              </div>
              <table class="table">
                <thead><tr><th>{{ t('relation') }}</th><th>{{ t('source') }}</th><th>{{ t('target') }}</th><th>{{ t('sentenceNo') }}</th><th>{{ t('evidence') }}</th></tr></thead>
                <tbody>
                  <tr v-for="(r, i) in report.relations" :key="i">
                    <td><span class="chip" :class="r.kind === 'person_achievement' ? 'accent' : (r.kind === 'event_year' ? 'ok' : 'warn')">{{ lang === 'zh' ? r.label_zh : r.label_en }}</span></td>
                    <td class="small bold">{{ r.source }}</td>
                    <td class="small">{{ r.target }}</td>
                    <td class="mono small">S{{ r.sentence }}</td>
                    <td class="small muted">{{ r.evidence }}</td>
                  </tr>
                  <tr v-if="!report.relations.length"><td colspan="5" class="center faint" style="padding:24px">{{ t('noEntities') }}</td></tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- ---------- 时间线 ---------- -->
          <div v-if="tab === 'timeline'" class="fade-in">
            <div class="card">
              <div class="card-title mb-8">{{ t('timelineTitle') }}</div>
              <div class="small faint mb-16">{{ t('timelineSub') }}</div>
              <div class="empty small" v-if="!report.timeline.length">{{ t('noTimeline') }}</div>
              <div class="timeline">
                <div class="tl-row" v-for="node in report.timeline" :key="node.year">
                  <div class="tl-year">{{ node.year }}</div>
                  <div class="tl-body">
                    <div class="tl-item" v-for="en in node.entries" :key="en.sentence">
                      <div class="small">{{ en.text }}</div>
                      <div class="tag-list mt-8">
                        <span class="chip t-person" v-for="p in en.persons" :key="p">{{ p }}</span>
                        <span class="chip t-achievement" v-for="a in en.achievements" :key="a">{{ a }}</span>
                        <span class="chip t-event" v-for="ev in en.events" :key="ev">{{ ev }}</span>
                        <span class="chip">S{{ en.sentence }}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- ---------- 主题聚类 ---------- -->
          <div v-if="tab === 'topics'" class="fade-in">
            <div class="grid side">
              <div class="card">
                <div class="between mb-8">
                  <div class="card-title">{{ t('topicsTitle') }}</div>
                  <span class="chip">{{ t('inertia') }} {{ report.topics.inertia }}</span>
                </div>
                <div class="small faint mb-8">{{ t('topicsSub') }}</div>
                <div class="empty small" v-if="!report.topics.points.length">{{ t('noTopics') }}</div>
                <div v-else v-html="scatterSvg"></div>
                <div class="legend mt-8">
                  <span class="legend-item" v-for="c in report.topics.clusters" :key="c.id">
                    <i :style="{ background: clusterColor(c.id) }"></i>{{ t('cluster') }} {{ c.id + 1 }} · {{ c.size }}
                  </span>
                </div>
                <div class="tiny faint mt-8">{{ t('explained') }}: {{ report.topics.explained.join(" / ") }}</div>
              </div>
              <div class="card">
                <div class="card-title mb-8">{{ t('topTerms') }}</div>
                <div class="cluster-card" v-for="c in report.topics.clusters" :key="c.id">
                  <div class="between">
                    <span class="chip" :style="{ borderColor: clusterColor(c.id), color: clusterColor(c.id) }">{{ t('cluster') }} {{ c.id + 1 }}</span>
                    <span class="tiny faint">{{ c.size }} {{ t('members') }}</span>
                  </div>
                  <div class="tag-list mt-8">
                    <span class="chip" v-for="term in c.terms" :key="term">{{ term }}</span>
                  </div>
                  <div class="tiny faint mt-8">{{ t('members') }}: {{ c.sentences.join(', ') }}</div>
                </div>
                <div class="divider"></div>
                <div class="card-title mb-8">{{ t('sources') }}</div>
                <div class="small muted" v-for="r in report.ranked.slice(0, 5)" :key="r.index">
                  <span class="chip">S{{ r.index }}</span> {{ r.text }}
                </div>
              </div>
            </div>
          </div>

          <!-- ---------- 教学案例 ---------- -->
          <div v-if="tab === 'case'" class="fade-in">
            <div class="card mb-16">
              <div class="row wrap">
                <div class="field" style="margin:0;min-width:150px">
                  <label class="label">{{ t('duration') }}</label>
                  <select class="select" v-model.number="caseDuration">
                    <option :value="30">30</option><option :value="45">45</option><option :value="60">60</option>
                  </select>
                </div>
                <div class="spacer" style="flex:1"></div>
                <button class="btn primary" @click="generateCase" :disabled="caseBusy">{{ caseBusy ? t('generatingCase') : t('generateCase') }}</button>
                <button class="btn ghost" v-if="caseData" @click="exportCase('zh')">{{ t('exportZh') }}</button>
                <button class="btn ghost" v-if="caseData" @click="exportCase('en')">{{ t('exportEn') }}</button>
              </div>
            </div>

            <div class="card" v-if="!caseData">
              <div class="empty"><div class="big">✎</div><div class="small">{{ t('noCase') }}</div></div>
            </div>

            <div v-else class="fade-in">
              <div class="case-hero mb-16">
                <div class="case-title">{{ lang === 'zh' ? caseData.title_zh : caseData.title_en }}</div>
                <div class="small faint">{{ caseData.duration }} {{ t('minutes') }} · {{ caseData.generated_on }}</div>
              </div>

              <div class="grid side mb-16">
                <div class="card">
                  <div class="card-title mb-8">{{ t('objectives') }}</div>
                  <div class="objective" v-for="(o, i) in caseData.objectives" :key="i">
                    <span class="chip accent">{{ objectiveKind(o) }}</span>
                    <div class="small mt-8">{{ lang === 'zh' ? o.zh : o.en }}</div>
                  </div>
                  <div class="divider"></div>
                  <div class="card-title mb-8">{{ t('opening') }}</div>
                  <div class="small">{{ lang === 'zh' ? caseData.intro.zh : caseData.intro.en }}</div>
                  <div class="quote-small" v-for="ev in caseData.intro.evidence" :key="ev.sentence">S{{ ev.sentence }} · {{ ev.text }}</div>
                </div>
                <div class="card">
                  <div class="card-title mb-8">{{ t('plan') }}</div>
                  <div class="plan-row" v-for="p in caseData.plan" :key="p.en">
                    <span class="mono">{{ p.minutes }}'</span>
                    <span class="small">{{ lang === 'zh' ? p.zh : p.en }}</span>
                  </div>
                  <div class="divider"></div>
                  <div class="card-title mb-8">{{ t('blackboard') }}</div>
                  <pre class="board">{{ boardText() }}</pre>
                </div>
              </div>

              <div class="card mb-16">
                <div class="card-title mb-8">{{ t('stories') }}</div>
                <div class="story" v-for="s in caseData.stories" :key="s.name">
                  <div class="between">
                    <div class="bold">{{ lang === 'zh' ? s.name : s.name_en }}</div>
                    <span class="chip">{{ t('score') }} {{ s.score }}</span>
                  </div>
                  <div class="small muted mt-8">{{ lang === 'zh' ? s.desc_zh : s.desc_en }}</div>
                  <div class="quote-small" v-for="q in s.quotes" :key="q.sentence">S{{ q.sentence }} · {{ q.text }}</div>
                  <div class="tag-list mt-8">
                    <span class="chip t-achievement" v-for="w in s.works" :key="w">{{ w }}</span>
                  </div>
                </div>
              </div>

              <div class="grid cols-2 mb-16">
                <div class="card">
                  <div class="card-title mb-8">{{ t('knowledge') }}</div>
                  <div class="small" v-for="(k, i) in caseData.knowledge" :key="i">
                    • {{ lang === 'zh' ? k.zh : k.en }}
                  </div>
                </div>
                <div class="card">
                  <div class="card-title mb-8">{{ t('values') }}</div>
                  <div class="value-card" v-for="v in caseData.values" :key="v.zh">
                    <div class="bold small">{{ caseValueLabel(v) }}</div>
                    <div class="tiny muted mt-8">{{ lang === 'zh' ? v.why_zh : v.why_en }}</div>
                    <div class="quote-small" v-for="ev in v.evidence" :key="ev.sentence">S{{ ev.sentence }} · {{ ev.text }}</div>
                  </div>
                </div>
              </div>

              <div class="grid cols-2">
                <div class="card">
                  <div class="card-title mb-8">{{ t('discussion') }}</div>
                  <ol class="case-list">
                    <li v-for="(q, i) in caseData.discussion" :key="i">{{ lang === 'zh' ? q.zh : q.en }}</li>
                  </ol>
                </div>
                <div class="card">
                  <div class="card-title mb-8">{{ t('homework') }}</div>
                  <ol class="case-list">
                    <li v-for="(h, i) in caseData.homework" :key="i">{{ lang === 'zh' ? h.zh : h.en }}</li>
                  </ol>
                  <div class="divider"></div>
                  <div class="card-title mb-8">{{ t('sources') }}</div>
                  <div class="tiny muted" v-for="s in caseData.sources" :key="s.sentence">S{{ s.sentence }} ({{ s.score }}) {{ s.text }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 案例归档 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ cases.length }} {{ t('savedCase') }}</div>
            <button class="btn sm" @click="loadCases">{{ t('open') }}</button>
          </div>
          <div class="empty" v-if="!cases.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
          <table class="table" v-else>
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('docTitle') }}</th><th>{{ t('duration') }}</th><th>{{ t('values') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="c in cases" :key="c.id">
                <td class="small faint nowrap">{{ UI.fmtDate(c.created_at) }}</td>
                <td class="small bold">{{ c.title }}</td>
                <td class="mono small">{{ c.duration }} {{ t('minutes') }}</td>
                <td><span class="chip" v-for="v in c.values" :key="v">{{ v }}</span></td>
                <td class="right"><div class="actions">
                  <button class="btn sm" @click="openCase(c)">{{ t('open') }}</button>
                  <button class="btn sm danger" @click="deleteCase(c)">{{ t('delete') }}</button>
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

    app.mount("#app");                                                              // 挂载
})();                                                                             // IIFE 结束
