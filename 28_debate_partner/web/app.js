// web/app.js —— “AI 辩论队队友”前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
//   1. 登录 / 注册；2. 主壳（侧边栏 + 顶栏）；
//   3. 立论：辩题、立场、论点卡、论证图、评分卡与四层提纲；
//   4. 攻击：Alpha-Beta 搜索出的三条攻击 + 对应防守；
//   5. 模拟辩论：多轮攻防聊天、用户反驳评分、谬误提示；
//   6. 论点库、历史、设置、管理端。
//
// 所有图表（环形、条形、论证图）都是手写 SVG，完全离线。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                 // 常用 Vue API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navCase: "Build the case",
            navAttack: "Opponent attack",
            navDebate: "Mock debate",
            navLibrary: "Argument library",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            caseTitle: "Build the case",
            caseSub: "Pick a motion and a side. The partner assembles a claim, three reasons with evidence, and pre-written rebuttals.",
            motion: "Motion",
            motionPlaceholder: "e.g. AI does more good than harm",
            side: "Your side",
            pro: "AI does more good",
            con: "AI does more harm",
            build: "Build the case",
            building: "Building…",
            libraryHint: "24 cards across technology, employment, ethics, education and safety.",
            claim: "Claim",
            reasons: "Reasons",
            reason: "Reason",
            evidence: "Evidence",
            rebuttal: "Prepared rebuttal",
            attackLine: "Opponent's best hit",
            outline: "Speaking outline",
            graph: "Argument graph",
            graphSub: "Claim at the top, reasons below it, evidence and rebuttals at the bottom. Dashed edges are defences.",
            score: "Argument strength",
            logic: "Logic",
            coverage: "Domain coverage",
            fallacyRisk: "Fallacy risk",
            relevance: "Topic relevance",
            strength: "Evidence strength",
            vulnerability: "Vulnerability",
            noCase: "No case yet",
            noCaseHint: "Choose a motion and a side, then press “Build the case”.",
            copyOutline: "Copy outline",
            copyOk: "Copied",
            downloadCase: "Download JSON",
            nodeDetail: "Selected node",
            clickNode: "Click a node to read it in full.",
            attackTitle: "Opponent attack simulation",
            attackSub: "The opponent is not a chatbot: minimax + alpha-beta walks the argument graph to find the cheapest way to hurt your case.",
            runAttack: "Run attack",
            attacking: "Searching…",
            target: "Target",
            severity: "Damage",
            defense: "Your defence",
            restore: "Recovered",
            valueAfter: "Case value after the exchange",
            engine: "Search engine",
            nodes: "Graph nodes",
            noAttack: "No attack yet",
            noAttackHint: "Build a case first, then let the opponent attack it.",
            summaryAttack: "Worst case",
            attackSaved: "Attack analysis complete",
            debateTitle: "Mock debate",
            debateSub: "Attack, defend, then type your own rebuttal. The partner scores it and flags logical fallacies.",
            rounds: "Rounds",
            startDebate: "Start simulation",
            yourRebuttal: "Your rebuttal",
            rebuttalPlaceholder: "Answer the last attack: state your reason, add evidence, and pre-empt their next move…",
            sendRebuttal: "Send & score",
            scoring: "Scoring…",
            opponent: "Opponent",
            yourTeam: "Your team",
            coach: "Coach",
            scoreCard: "Score card",
            overall: "Overall",
            wordCount: "Content words",
            fallacy: "Fallacy check",
            noFallacy: "No fallacy detected — good.",
            strengths: "What works",
            improve: "What to improve",
            closing: "Question from the judge",
            noDebate: "Debate not started",
            noDebateHint: "Start a simulation to see attack and defence turns.",
            libraryTitle: "Argument library",
            librarySub: "24 reusable cards. Every card carries evidence strength, vulnerability, the opponent's best hit and a standard defence.",
            allDomains: "All domains",
            allSides: "Both sides",
            cards: "cards",
            filterDomain: "Domain",
            filterSide: "Side",
            historyTitle: "History",
            historySub: "Cases, attacks, debates and scores saved for this account.",
            noHistory: "Nothing recorded yet.",
            delete: "Delete",
            deleted: "Deleted",
            settingsTitle: "Settings",
            settingsSub: "Account, preferences and the algorithms behind this partner.",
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
            authTitle: "Build the case. Then let the opponent break it.",
            authSub: "A debate partner that assembles an argument graph, attacks it with minimax, scores your rebuttals and flags fallacies — all offline.",
            authPoint1: "Claim, reasons, evidence and prepared rebuttals",
            authPoint2: "Alpha-beta search finds your weakest link",
            authPoint3: "Per-sentence scoring with fallacy detection",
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
            guestNote: "Sign in to save your cases",
            createdAt: "Created",
            saved: "Saved",
            welcomeUser: "Signed in as",
            noData: "No data yet",
            topicRequired: "Write a motion first.",
            caseDone: "Case built",
            roundLabel: "Round",
            replyFirst: "Write your rebuttal first.",
        },
        zh: {                                                                       // 中文
            cancel: "取消",
            navCase: "立论",
            navAttack: "对手攻击",
            navDebate: "模拟辩论",
            navLibrary: "论点库",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            caseTitle: "建立你的立论",
            caseSub: "选好辩题与立场，队友会组装主张、三条带证据的理由，以及预先写好的反驳预案。",
            motion: "辩题",
            motionPlaceholder: "例如：人工智能利大于弊还是弊大于利",
            side: "你的立场",
            pro: "人工智能利大于弊",
            con: "人工智能弊大于利",
            build: "开始立论",
            building: "构建中…",
            libraryHint: "24 张论点卡，覆盖科技、就业、伦理、教育、安全五大领域。",
            claim: "主张",
            reasons: "理由",
            reason: "理由",
            evidence: "证据",
            rebuttal: "反驳预案",
            attackLine: "对手最强一击",
            outline: "口播提纲",
            graph: "论证图",
            graphSub: "顶部是主张，中间是理由，底部是证据与反驳预案；虚线表示防守关系。",
            score: "论证强度",
            logic: "逻辑",
            coverage: "领域覆盖",
            fallacyRisk: "谬误风险",
            relevance: "辩题相关度",
            strength: "证据强度",
            vulnerability: "易受攻击度",
            noCase: "还没有立论",
            noCaseHint: "选择辩题与立场，然后点“开始立论”。",
            copyOutline: "复制提纲",
            copyOk: "已复制",
            downloadCase: "下载 JSON",
            nodeDetail: "选中的节点",
            clickNode: "点击节点查看完整内容。",
            attackTitle: "对手攻击模拟",
            attackSub: "对手不是聊天机器人：minimax + Alpha-Beta 在论证图上搜索，找出最省力地打击你论证的路径。",
            runAttack: "运行攻击",
            attacking: "搜索中…",
            target: "目标",
            severity: "伤害",
            defense: "我方防守",
            restore: "恢复量",
            valueAfter: "交锋后的论证价值",
            engine: "搜索引擎",
            nodes: "论证图节点",
            noAttack: "还没有攻击结果",
            noAttackHint: "先建立立论，再让对手来攻击。",
            summaryAttack: "最坏情况",
            attackSaved: "攻击分析完成",
            debateTitle: "模拟辩论",
            debateSub: "对手攻击、我方防守，然后你亲自输入反驳；队友会给它打分并标出逻辑谬误。",
            rounds: "轮数",
            startDebate: "开始模拟",
            yourRebuttal: "你的反驳",
            rebuttalPlaceholder: "回应刚才的攻击：给出理由、补充证据，并预先化解对手的下一步……",
            sendRebuttal: "发送并评分",
            scoring: "评分中…",
            opponent: "对手",
            yourTeam: "我方",
            coach: "教练",
            scoreCard: "评分卡",
            overall: "总分",
            wordCount: "实词数",
            fallacy: "谬误检查",
            noFallacy: "未检测到谬误——很好。",
            strengths: "做得好的地方",
            improve: "需要改进的地方",
            closing: "评委关心的问题",
            noDebate: "尚未开始辩论",
            noDebateHint: "开始一次模拟，查看攻防回合。",
            libraryTitle: "论点库",
            librarySub: "24 张可复用卡片；每张都带证据强度、易受攻击度、对手最强一击与标准防守。",
            allDomains: "全部领域",
            allSides: "正反双方",
            cards: "张",
            filterDomain: "领域",
            filterSide: "立场",
            historyTitle: "历史记录",
            historySub: "当前账号的立论、攻击、辩论与评分记录。",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好，以及本应用使用的算法。",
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
            totalUsers: "用户总数",
            admins: "管理员",
            activeUsers: "启用中",
            todayNew: "今日新增",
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
            totalRecords: "业务记录",
            auditEvents: "审计事件",
            todayEvents: "今日事件",
            uptime: "运行时长",
            actionsDist: "动作分布",
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",
            authTitle: "先立论，再让对手把它拆掉。",
            authSub: "一个会组装论证图、用 minimax 攻击、给你的反驳打分并标出谬误的辩论队友——全程离线。",
            authPoint1: "主张、理由、证据与反驳预案一次成型",
            authPoint2: "Alpha-Beta 搜索找出你最脆弱的一环",
            authPoint3: "逐句评分 + 谬误检测",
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
            guestNote: "登录后可保存立论",
            createdAt: "创建于",
            saved: "已保存",
            welcomeUser: "当前登录",
            noData: "暂无数据",
            topicRequired: "请先填写辩题。",
            caseDone: "立论已生成",
            roundLabel: "第",
            replyFirst: "请先写下你的反驳。",
        },
    };                                                                             // 字典结束

    const STANCE_LABEL = {pro: {en: "Pro", zh: "正方"}, con: {en: "Con", zh: "反方"}};  // 立场标签

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "",
                name_zh: "",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17858,
                version: "1.0.0",
                accent: "#4338ca",
                accent2: "#f59e0b"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                        // 语言
            const theme = ref(UI.getTheme());                                          // 主题
            const user = ref(null);                                                    // 用户
            const page = ref("case");                                                  // 当前页面
            const authMode = ref("login");                                             // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 表单
            const authBusy = ref(false);                                               // 认证中

            // ---------------- 立论状态
            const topicEn = ref("AI does more good than harm");                        // 默认英文辩题
            const topicZh = ref("人工智能利大于弊还是弊大于利");                            // 默认中文辩题
            const stance = ref("pro");                                                 // 立场
            const caseData = ref(null);                                                // 立论结果
            const caseBusy = ref(false);                                               // 构建中
            const selectedNode = ref(null);                                            // 论证图选中节点

            // ---------------- 攻击状态
            const attackData = ref(null);                                              // 攻击结果
            const attackBusy = ref(false);                                             // 搜索中

            // ---------------- 辩论 / 评分
            const debateData = ref(null);                                              // 辩论结果
            const debateBusy = ref(false);                                             // 辩论中
            const message = ref("");                                                   // 用户反驳
            const rounds = ref(3);                                                     // 轮数
            const scoreData = ref(null);                                               // 最近一次评分

            // ---------------- 论点库
            const library = ref({arguments: [], domains: []});                        // 论点库
            const libDomain = ref("all");                                              // 领域筛选
            const libStance = ref("all");                                              // 立场筛选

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
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 缺失回退
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? (zh || en) : (en || zh);
            };  // 双语
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 管理员
            const pageTitle = computed(function () {                                   // 顶栏标题
                const map = {
                    case: "caseTitle", attack: "attackTitle", debate: "debateTitle",
                    library: "libraryTitle", history: "historyTitle", settings: "settingsTitle",
                    users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };  // 映射
                return t(map[page.value] || "caseTitle");                                // 返回
            });
            const navGroups = computed(function () {                                   // 导航
                const groups = [{
                    label: t("navCase"), items: [
                        {id: "case", icon: "◈", key: "navCase"},
                        {id: "attack", icon: "⚔", key: "navAttack"},
                        {id: "debate", icon: "✦", key: "navDebate"},
                        {id: "library", icon: "▤", key: "navLibrary"},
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
            const caseScoreColor = computed(function () {                               // 分数环颜色
                if (!caseData.value) {
                    return "var(--accent)";
                }                           // 无数据
                const s = caseData.value.score.overall;                                    // 分数
                return s >= 75 ? "var(--ok)" : (s >= 55 ? "var(--warn)" : "var(--danger)"); // 三档
            });
            const scoreBars = computed(function () {                                    // 评分维度条
                if (!caseData.value) {
                    return [];
                }                                        // 无数据
                const s = caseData.value.score;                                            // 简写
                return [
                    {key: "logic", value: s.logic},                                        // 逻辑
                    {key: "evidence", value: s.evidence},                                  // 证据
                    {key: "coverage", value: s.coverage},                                  // 覆盖
                    {key: "rebuttal", value: s.rebuttal},                                  // 反驳
                    {key: "fallacyRisk", value: s.fallacy_risk, inverted: true},            // 谬误风险（越低越好）
                ];
            });
            const libraryFiltered = computed(function () {                              // 论点库过滤
                return library.value.arguments.filter(function (a) {                       // 双条件
                    return (libDomain.value === "all" || a.domain === libDomain.value) &&    // 领域
                        (libStance.value === "all" || a.stance === libStance.value);      // 立场
                });
            });
            const graphSvg = computed(function () {                                      // 论证图 SVG
                if (!caseData.value) {
                    return "";
                }                                        // 无数据
                return renderGraph(caseData.value.graph);                                  // 渲染
            });
            const debateScore = computed(function () {                                   // 最近一次辩论评分
                return debateData.value && debateData.value.evaluation ? debateData.value.evaluation : scoreData.value;  // 优先辩论
            });

            // 论证图布局：固定三层坐标，节点多也不会重叠。
            function renderGraph(graph) {                                                // 渲染 SVG 字符串
                const width = 780, height = 430;                                          // 画布尺寸
                const claim = graph.nodes.find(function (n) {
                    return n.kind === "claim";
                });  // 根节点
                const reasons = graph.nodes.filter(function (n) {
                    return n.kind === "reason";
                });  // 理由节点
                const pos = {};                                                           // id -> 坐标
                pos[claim.id] = {x: width / 2, y: 46};                                   // 主张居中置顶
                const gap = width / (reasons.length + 1);                                  // 理由水平间距
                reasons.forEach(function (r, i) {                                          // 遍历理由
                    const x = gap * (i + 1);                                                 // 横坐标
                    pos[r.id] = {x: x, y: 178};                                            // 坐标
                    const ev = graph.nodes.find(function (n) {
                        return n.kind === "evidence" && n.domain === r.domain;
                    });  // 按领域找对应证据
                    const rb = graph.nodes.find(function (n) {
                        return n.kind === "rebuttal" && n.domain === r.domain;
                    });  // 按领域找对应反驳
                    if (ev && !pos[ev.id]) {
                        pos[ev.id] = {x: x, y: 300};
                    }                 // 证据在理由正下方
                    if (rb && !pos[rb.id]) {
                        pos[rb.id] = {x: x, y: 385};
                    }                 // 反驳预案再下一层
                });
                // 兜底：没有被分配坐标的节点统一放到第三层，避免画不出来。
                let extra = 0;                                                            // 计数器
                graph.nodes.forEach(function (n) {                                         // 遍历
                    if (!pos[n.id]) {
                        pos[n.id] = {x: 80 + extra * 120, y: 330};
                        extra += 1;
                    }  // 兜底坐标
                });
                const color = {support: "#4338ca", evidence: "#0ea5e9", defense: "#f59e0b"};  // 边颜色
                let edgesSvg = "";                                                        // 边
                graph.edges.forEach(function (e) {                                         // 遍历边
                    const a = pos[e.source], b = pos[e.target];                             // 两端坐标
                    if (!a || !b) {
                        return;
                    }                                                // 缺坐标
                    const dash = e.kind === "defense" ? ' stroke-dasharray="5 5"' : "";       // 防守用虚线
                    edgesSvg += '<line x1="' + a.x + '" y1="' + a.y + '" x2="' + b.x + '" y2="' + b.y +
                        '" stroke="' + (color[e.kind] || "#8b93a7") + '" stroke-width="1.6" opacity="0.75"' + dash + '/>';  // 连线
                });
                let nodesSvg = "";                                                        // 节点
                graph.nodes.forEach(function (n) {                                         // 遍历节点
                    const p = pos[n.id];                                                    // 坐标
                    const w = n.kind === "claim" ? 260 : (n.kind === "reason" ? 176 : 176);   // 节点宽度
                    const h = n.kind === "claim" ? 52 : 44;                                 // 高度
                    const fill = n.kind === "claim" ? "var(--accent-soft)" : (n.kind === "reason" ? "var(--surface-2)" : "var(--bg-2)");  // 填充
                    const label = ((lang.value === "zh" ? n.label_zh : n.label_en) || "").slice(0, 22);  // 截断文本
                    nodesSvg += '<g class="gnode" data-id="' + n.id + '" style="cursor:pointer">' +
                        '<rect x="' + (p.x - w / 2) + '" y="' + (p.y - h / 2) + '" width="' + w + '" height="' + h +
                        '" rx="9" fill="' + fill + '" stroke="var(--line)" stroke-width="1"/>' +
                        '<text x="' + p.x + '" y="' + (p.y + 4) + '" text-anchor="middle" style="fill:var(--text);font-size:10.5px">' +
                        UI.escape(label) + '</text>' +
                        '<title>' + UI.escape(lang.value === "zh" ? n.label_zh : n.label_en) + '</title></g>';  // 节点
                });
                return '<svg class="arg-graph" viewBox="0 0 ' + width + " " + height + '" role="img">' + edgesSvg + nodesSvg + "</svg>";  // 返回
            }

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 记住
                document.documentElement.setAttribute("lang", lang.value);                 // 同步
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                 // 应用
            }

            function go(target) {                                                       // 导航
                page.value = target;                                                      // 设置页面
                if (target === "library") {
                    loadLibrary();
                }                              // 论点库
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
                window.scrollTo({top: 0, behavior: "smooth"});                          // 回顶
            }

            function initials(name) {
                return UI.initials(name);
            }                       // 头像
            function hexToSoft(hex) {                                                   // 十六进制转淡色
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                           // 匹配
                if (!m) {
                    return "rgba(67,56,202,0.14)";
                }                                // 默认
                const n = parseInt(m[1], 16);                                             // 数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;               // 通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                        // 返回
            }

            function stanceName(value) {                                                // 立场显示名
                const item = STANCE_LABEL[value] || STANCE_LABEL.pro;                      // 取值
                return lang.value === "zh" ? item.zh : item.en;                            // 按语言
            }

            function domainName(key) {                                                  // 领域显示名
                const found = library.value.domains.find(function (d) {
                    return d.key === key;
                });  // 查找
                return found ? (lang.value === "zh" ? found.zh : found.en) : key;           // 返回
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

            async function afterLogin(userData) {                                       // 登录后
                user.value = userData;                                                    // 保存用户
                page.value = "case";                                                      // 回立论
                await Promise.all([loadLibrary(), buildCase()]);                          // 预载论点库并自动立论
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                caseData.value = null;                                                    // 清立论
                attackData.value = null;                                                  // 清攻击
            }

            function handleUnauthorized() {                                             // 401
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 提示
            }

            // ---------------- 立论
            function casePayload() {                                                    // 统一请求体
                return {topic_en: topicEn.value, topic_zh: topicZh.value, stance: stance.value, lang: lang.value};  // 返回
            }

            async function buildCase() {                                                // 调用 /case
                if (!topicEn.value.trim() && !topicZh.value.trim()) {                      // 校验
                    UI.toast(t("topicRequired"), "warn");                                  // 提示
                    return;                                                                // 结束
                }
                caseBusy.value = true;                                                    // 忙碌
                try {
                    caseData.value = await UI.post("/api/engine/case", casePayload());       // 请求
                    selectedNode.value = null;                                               // 清选中
                    attackData.value = null;                                                 // 清旧攻击
                    if (user.value) {
                        UI.toast(t("caseDone"), "ok");
                    }                        // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    caseBusy.value = false;
                }                                       // 收尾
            }

            function pickNode(event) {                                                  // 点击论证图节点
                const target = event.target.closest ? event.target.closest(".gnode") : null;  // 找最近的 g
                if (!target || !caseData.value) {
                    return;
                }                                // 未命中
                const id = target.getAttribute("data-id");                                // 取 id
                selectedNode.value = caseData.value.graph.nodes.find(function (n) {
                    return n.id === id;
                }) || null;  // 查找
            }

            function outlineText() {                                                    // 提纲纯文本
                if (!caseData.value) {
                    return "";
                }                                        // 无数据
                return (lang.value === "zh" ? caseData.value.outline.zh : caseData.value.outline.en).join("\n");  // 拼接
            }

            async function copyOutline() {                                              // 复制提纲
                await UI.copy(outlineText());                                              // 复制
                UI.toast(t("copyOk"), "ok");                                              // 提示
            }

            function downloadCase() {                                                   // 下载 JSON
                if (!caseData.value) {
                    return;
                }                                          // 无数据
                UI.download("debate-case.json", JSON.stringify(caseData.value, null, 2), "application/json");  // 下载
            }

            // ---------------- 攻击
            async function runAttack() {                                                // 调用 /attack
                if (!caseData.value) {
                    UI.toast(t("noCaseHint"), "warn");
                    return;
                }        // 必须已有立论
                attackBusy.value = true;                                                  // 忙碌
                try {
                    attackData.value = await UI.post("/api/engine/attack", casePayload());   // 请求
                    UI.toast(t("attackSaved"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    attackBusy.value = false;
                }                                     // 收尾
            }

            // ---------------- 辩论
            async function startDebate() {                                              // 调用 /debate
                if (!caseData.value) {
                    UI.toast(t("noCaseHint"), "warn");
                    return;
                }        // 必须已有立论
                debateBusy.value = true;                                                  // 忙碌
                try {
                    debateData.value = await UI.post("/api/engine/debate", Object.assign(casePayload(), {
                        rounds: Number(rounds.value), message: message.value,                   // 轮数与用户发言
                    }));
                    if (message.value.trim()) {
                        scoreData.value = debateData.value.evaluation;
                        message.value = "";
                    }  // 保存评分并清空
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    debateBusy.value = false;
                }                                     // 收尾
            }

            async function sendRebuttal() {                                             // 只评分
                if (!message.value.trim()) {
                    UI.toast(t("replyFirst"), "warn");
                    return;
                }   // 校验
                debateBusy.value = true;                                                  // 忙碌
                try {
                    const body = Object.assign(casePayload(), {
                        text: message.value,
                        message: message.value,
                        rounds: Number(rounds.value)
                    });  // 请求体
                    scoreData.value = await UI.post("/api/engine/score", body);               // 评分
                    await startDebate();                                                     // 再跑一次多轮辩论（会带上用户发言）
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
                finally {
                    debateBusy.value = false;
                }                                     // 收尾
            }

            function turnClass(role) {                                                  // 气泡样式
                return role === "opponent" ? "opponent" : (role === "defense" ? "defense" : (role === "user" ? "user" : "coach"));  // 映射
            }

            // ---------------- 论点库
            async function loadLibrary() {                                              // 拉论点库
                try {
                    library.value = await UI.get("/api/engine/library");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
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
                UI.onUnauthorized = handleUnauthorized;                                    // 401
                UI.setTheme(theme.value);                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                  // 语言
                try {
                    const m = await UI.get("/api/meta");                                      // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                         // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#4338ca");      // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");   // 辅色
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
                topicEn, topicZh, stance, caseData, caseBusy, selectedNode,
                attackData, attackBusy, debateData, debateBusy, message, rounds, scoreData,
                library, libDomain, libStance, history, users, userStats, audit, stats,
                pwdForm, feedback, navGroups, pageTitle, isAdmin,
                caseScoreColor, scoreBars, libraryFiltered, graphSvg, debateScore,
                toggleLang, toggleTheme, go, initials, localText, stanceName, domainName,
                submitAuth, afterLogin, logout, buildCase, pickNode,
                outlineText, copyOutline, downloadCase, runAttack,
                startDebate, sendRebuttal, turnClass, loadLibrary,
                loadHistory, deleteRecord, updatePassword, submitFeedback,
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,
                loadAudit, exportAudit, loadStats, actionBars,
            };                                                                           // 结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">DP</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 28</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('caseSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('attackSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('debateSub') }}</span></div></div>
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
      <div class="brand-mark">DP</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 28 · Debate partner</div>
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
      <!-- ================= 立论 ================= -->
      <section v-if="page === 'case'" class="fade-in">
        <div class="page-head"><h2>{{ t('caseTitle') }}</h2><p>{{ t('caseSub') }}</p></div>

        <div class="card mb-16">
          <div class="setup-grid">
            <div class="field">
              <label class="label">{{ t('motion') }} (EN)</label>
              <input class="input" v-model="topicEn" :placeholder="t('motionPlaceholder')" @keyup.enter="buildCase" />
            </div>
            <div class="field">
              <label class="label">{{ t('motion') }} (中文)</label>
              <input class="input" v-model="topicZh" :placeholder="t('motionPlaceholder')" @keyup.enter="buildCase" />
            </div>
            <div class="field">
              <label class="label">{{ t('side') }}</label>
              <div class="seg">
                <button :class="{ on: stance === 'pro' }" @click="stance = 'pro'; buildCase()">{{ t('pro') }}</button>
                <button :class="{ on: stance === 'con' }" @click="stance = 'con'; buildCase()">{{ t('con') }}</button>
              </div>
            </div>
          </div>
          <div class="row wrap mt-8">
            <button class="btn primary" @click="buildCase" :disabled="caseBusy">{{ caseBusy ? t('building') : t('build') }}</button>
            <button class="btn ghost" @click="downloadCase" :disabled="!caseData">{{ t('downloadCase') }}</button>
            <span class="small faint">{{ t('libraryHint') }}</span>
          </div>
        </div>

        <div class="grid side" v-if="caseData">
          <div class="col">
            <div class="card">
              <div class="card-head">
                <div class="card-title">{{ t('claim') }}</div><div class="spacer"></div>
                <span class="chip accent">{{ stanceName(caseData.stance) }}</span>
              </div>
              <div class="claim-text">{{ lang === 'zh' ? caseData.claim_zh : caseData.claim_en }}</div>
              <div class="tiny faint mt-8">{{ lang === 'zh' ? caseData.topic_zh : caseData.topic_en }}</div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('reasons') }}</div>
              <div class="reason" v-for="r in caseData.reasons" :key="r.id">
                <div class="between">
                  <div class="row"><span class="chip accent">{{ lang === 'zh' ? r.domain_zh : r.domain_en }}</span>
                    <b class="small">{{ lang === 'zh' ? r.claim_zh : r.claim_en }}</b></div>
                  <span class="chip">{{ Math.round(r.relevance * 100) }}%</span>
                </div>
                <div class="reason-block"><span class="tag">{{ t('evidence') }}</span>{{ lang === 'zh' ? r.evidence_zh : r.evidence_en }}</div>
                <div class="reason-block defense"><span class="tag">{{ t('rebuttal') }}</span>{{ lang === 'zh' ? r.rebuttal_zh : r.rebuttal_en }}</div>
                <div class="reason-block attack"><span class="tag">{{ t('attackLine') }}</span>{{ lang === 'zh' ? r.attack_zh : r.attack_en }}</div>
                <div class="row wrap mt-8">
                  <span class="tiny faint">{{ t('strength') }} {{ Math.round(r.strength * 100) }}%</span>
                  <span class="tiny faint">{{ t('vulnerability') }} {{ Math.round(r.vulnerability * 100) }}%</span>
                </div>
              </div>
            </div>

            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('graph') }}</div><div class="spacer"></div>
                <span class="chip">{{ t('nodes') }} {{ caseData.graph.nodes.length }}</span>
              </div>
              <div class="small faint mb-8">{{ t('graphSub') }}</div>
              <div @click="pickNode" v-html="graphSvg"></div>
              <div class="node-detail" v-if="selectedNode">
                <div class="tiny faint">{{ t('nodeDetail') }} · {{ selectedNode.kind }}</div>
                <div class="small mt-8">{{ lang === 'zh' ? selectedNode.label_zh : selectedNode.label_en }}</div>
              </div>
              <div class="tiny faint mt-8" v-else>{{ t('clickNode') }}</div>
            </div>
          </div>

          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('score') }}</div>
              <div class="score-head">
                <div v-html="UI.donut(caseData.score.overall / 100, { size: 104, stroke: 10, color: caseScoreColor })"></div>
                <div class="grow">
                  <div class="small muted">{{ lang === 'zh' ? caseData.score.explain_zh : caseData.score.explain_en }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="meter-row" v-for="b in scoreBars" :key="b.key">
                <span class="name">{{ t(b.key) }}</span>
                <div class="bar"><i :style="{ width: b.value + '%', background: b.inverted ? 'var(--danger)' : 'linear-gradient(90deg, var(--accent), var(--accent-2))' }"></i></div>
                <span class="val">{{ b.value }}</span>
              </div>
            </div>
            <div class="card">
              <div class="card-head"><div class="card-title">{{ t('outline') }}</div><div class="spacer"></div>
                <button class="btn sm ghost" @click="copyOutline">{{ t('copyOutline') }}</button>
              </div>
              <div class="outline">
                <div class="outline-line" v-for="(line, i) in (lang === 'zh' ? caseData.outline.zh : caseData.outline.en)" :key="i">{{ line }}</div>
              </div>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('navAttack') }}</div>
              <p class="small muted">{{ t('attackSub') }}</p>
              <button class="btn primary block mt-12" @click="go('attack'); runAttack()" :disabled="attackBusy">{{ t('runAttack') }}</button>
            </div>
          </div>
        </div>

        <div class="card" v-else>
          <div class="empty"><div class="big">◈</div><div class="bold">{{ t('noCase') }}</div><div class="small">{{ t('noCaseHint') }}</div>
            <button class="btn primary mt-12" @click="buildCase" :disabled="caseBusy">{{ t('build') }}</button></div>
        </div>
      </section>

      <!-- ================= 攻击 ================= -->
      <section v-if="page === 'attack'" class="fade-in">
        <div class="page-head"><h2>{{ t('attackTitle') }}</h2><p>{{ t('attackSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <span class="chip accent">{{ stanceName(stance) }}</span>
            <span class="chip">{{ lang === 'zh' ? topicZh : topicEn }}</span>
            <div class="spacer" style="flex:1"></div>
            <button class="btn primary" @click="runAttack" :disabled="attackBusy || !caseData">{{ attackBusy ? t('attacking') : t('runAttack') }}</button>
          </div>
        </div>

        <div class="grid side" v-if="attackData">
          <div class="col">
            <div class="card" v-for="a in attackData.attacks" :key="a.index">
              <div class="card-head">
                <div class="card-title">#{{ a.index }} · {{ t('target') }}: {{ lang === 'zh' ? a.target_claim_zh : a.target_claim_en }}</div>
                <div class="spacer"></div>
                <span class="chip danger">{{ t('severity') }} {{ Math.round(a.severity * 100) }}%</span>
              </div>
              <div class="attack-line">{{ lang === 'zh' ? a.attack_zh : a.attack_en }}</div>
              <div class="reason-block defense mt-12"><span class="tag">{{ t('defense') }}</span>{{ lang === 'zh' ? a.defense_zh : a.defense_en }}</div>
              <div class="tiny faint mt-8">{{ t('restore') }} {{ Math.round(a.restore * 100) }}%</div>
            </div>
          </div>
          <div class="col">
            <div class="card">
              <div class="card-title mb-8">{{ t('valueAfter') }}</div>
              <div class="score-head">
                <div v-html="UI.donut(attackData.value_after / 100, { size: 104, stroke: 10, color: 'var(--warn)' })"></div>
                <div class="grow small muted">{{ lang === 'zh' ? attackData.summary_zh : attackData.summary_en }}</div>
              </div>
              <div class="kv mt-12">
                <dt>{{ t('engine') }}</dt><dd>minimax + α-β</dd>
                <dt>{{ t('nodes') }}</dt><dd>{{ attackData.nodes_explored }}</dd>
              </div>
              <p class="small muted mt-8">{{ lang === 'zh' ? attackData.engine_zh : attackData.engine_en }}</p>
            </div>
            <div class="card">
              <div class="card-title mb-8">{{ t('graph') }}</div>
              <div @click="pickNode" v-html="graphSvg"></div>
            </div>
          </div>
        </div>

        <div class="card" v-else>
          <div class="empty"><div class="big">⚔</div><div class="bold">{{ t('noAttack') }}</div><div class="small">{{ t('noAttackHint') }}</div>
            <button class="btn primary mt-12" @click="runAttack" :disabled="attackBusy || !caseData">{{ t('runAttack') }}</button></div>
        </div>
      </section>

      <!-- ================= 模拟辩论 ================= -->
      <section v-if="page === 'debate'" class="fade-in">
        <div class="page-head"><h2>{{ t('debateTitle') }}</h2><p>{{ t('debateSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('debateTitle') }}</div><div class="spacer"></div>
              <span class="chip">{{ t('rounds') }} {{ rounds }}</span>
            </div>
            <div class="row wrap mb-16">
              <div class="seg">
                <button v-for="n in 5" :key="n" :class="{ on: rounds === n }" @click="rounds = n">{{ n }}</button>
              </div>
              <button class="btn sm" @click="startDebate" :disabled="debateBusy || !caseData">{{ t('startDebate') }}</button>
            </div>
            <div class="debate" v-if="debateData">
              <div class="turn" v-for="(turn, i) in debateData.turns" :key="i" :class="turnClass(turn.role)">
                <div class="turn-head">
                  <span class="chip" :class="turn.role === 'opponent' ? 'danger' : (turn.role === 'defense' ? 'ok' : 'accent')">{{ lang === 'zh' ? turn.label_zh : turn.label_en }}</span>
                  <span class="tiny faint" v-if="turn.round">{{ t('roundLabel') }} {{ turn.round }}</span>
                  <span class="tiny faint" v-if="turn.score !== null && turn.score !== undefined">{{ t('overall') }} {{ turn.score }}</span>
                </div>
                <div class="turn-body">{{ lang === 'zh' ? turn.text_zh : turn.text_en }}</div>
              </div>
              <div class="closing">{{ lang === 'zh' ? debateData.closing_zh : debateData.closing_en }}</div>
            </div>
            <div class="empty" v-else><div class="big">✦</div><div class="bold">{{ t('noDebate') }}</div><div class="small">{{ t('noDebateHint') }}</div></div>

            <div class="composer mt-16">
              <textarea class="textarea" v-model="message" :placeholder="t('rebuttalPlaceholder')" @keydown.enter.exact.prevent="sendRebuttal"></textarea>
              <button class="btn primary" @click="sendRebuttal" :disabled="debateBusy || !message.trim()">{{ debateBusy ? t('scoring') : t('sendRebuttal') }}</button>
            </div>
          </div>

          <div class="col">
            <div class="card" v-if="debateScore">
              <div class="card-title mb-8">{{ t('scoreCard') }}</div>
              <div class="score-head">
                <div v-html="UI.donut(debateScore.overall / 100, { size: 100, stroke: 10, color: debateScore.overall >= 60 ? 'var(--ok)' : 'var(--warn)' })"></div>
                <div class="grow">
                  <div class="small muted">{{ lang === 'zh' ? debateScore.feedback_zh : debateScore.feedback_en }}</div>
                  <div class="tiny faint mt-8">{{ t('wordCount') }} {{ debateScore.word_count }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="meter-row" v-for="k in ['logic','evidence','relevance','rebuttal']" :key="k">
                <span class="name">{{ t(k) }}</span>
                <div class="bar"><i :style="{ width: (debateScore[k] || 0) + '%' }"></i></div>
                <span class="val">{{ debateScore[k] || 0 }}</span>
              </div>
            </div>
            <div class="card" v-if="debateScore">
              <div class="card-title mb-8">{{ t('fallacy') }}</div>
              <div v-if="!debateScore.fallacies || !debateScore.fallacies.length" class="small ok-text">{{ t('noFallacy') }}</div>
              <div class="fallacy" v-for="f in debateScore.fallacies" :key="f.key">
                <div class="between"><b class="small">{{ lang === 'zh' ? f.zh : f.en }}</b><span class="chip danger">{{ f.key }}</span></div>
                <div class="small muted mt-8">{{ lang === 'zh' ? f.explain_zh : f.explain_en }}</div>
                <div class="quote mt-8">“{{ f.snippet }}”</div>
              </div>
            </div>
            <div class="card" v-if="debateScore">
              <div class="card-title mb-8">{{ t('strengths') }}</div>
              <div class="small muted" v-for="(s, i) in (lang === 'zh' ? debateScore.strengths_zh : debateScore.strengths_en)" :key="'s' + i">· {{ s }}</div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('improve') }}</div>
              <div class="small muted" v-for="(s, i) in (lang === 'zh' ? debateScore.improve_zh : debateScore.improve_en)" :key="'i' + i">· {{ s }}</div>
            </div>
            <div class="card" v-if="!debateScore">
              <div class="card-title mb-8">{{ t('scoreCard') }}</div>
              <div class="small faint">{{ t('noDebateHint') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 论点库 ================= -->
      <section v-if="page === 'library'" class="fade-in">
        <div class="page-head"><h2>{{ t('libraryTitle') }}</h2><p>{{ t('librarySub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="field" style="margin:0;min-width:180px">
              <label class="label">{{ t('filterDomain') }}</label>
              <select class="select" v-model="libDomain">
                <option value="all">{{ t('allDomains') }}</option>
                <option v-for="d in library.domains" :key="d.key" :value="d.key">{{ lang === 'zh' ? d.zh : d.en }}</option>
              </select>
            </div>
            <div class="field" style="margin:0;min-width:160px">
              <label class="label">{{ t('filterSide') }}</label>
              <select class="select" v-model="libStance">
                <option value="all">{{ t('allSides') }}</option>
                <option value="pro">{{ t('pro') }}</option>
                <option value="con">{{ t('con') }}</option>
              </select>
            </div>
            <div class="spacer" style="flex:1"></div>
            <span class="chip">{{ libraryFiltered.length }} {{ t('cards') }}</span>
          </div>
        </div>
        <div class="grid cols-2">
          <div class="card lib-card" v-for="a in libraryFiltered" :key="a.id">
            <div class="between">
              <div class="row"><span class="chip accent">{{ domainName(a.domain) }}</span>
                <span class="chip" :class="a.stance === 'pro' ? 'ok' : 'danger'">{{ stanceName(a.stance) }}</span></div>
              <span class="chip">{{ Math.round(a.strength * 100) }}%</span>
            </div>
            <div class="lib-claim mt-8">{{ lang === 'zh' ? a.claim_zh : a.claim_en }}</div>
            <div class="reason-block"><span class="tag">{{ t('evidence') }}</span>{{ lang === 'zh' ? a.evidence_zh : a.evidence_en }}</div>
            <div class="reason-block attack"><span class="tag">{{ t('attackLine') }}</span>{{ lang === 'zh' ? a.attack_zh : a.attack_en }}</div>
            <div class="reason-block defense"><span class="tag">{{ t('defense') }}</span>{{ lang === 'zh' ? a.defense_zh : a.defense_en }}</div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.items.length"><div class="big">◷</div><div class="bold">{{ t('noHistory') }}</div>
            <button class="btn primary mt-12" @click="go('case')">{{ t('navCase') }}</button></div>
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
