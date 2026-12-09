// app.js —— “中医药方推荐与禁忌核查”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，右上角一键切换）；
// 2. Vue 应用：登录 / 推荐 / 配伍禁忌核查 / 知识库（方剂 + 药材）/ 历史 / 设置 / 管理端；
// 3. 知识图谱用分层 SVG 现场绘制（服务端给坐标），禁忌边用红色虚线；
// 4. 所有请求通过 UI.request，统一处理令牌、错误与 401。
//
// 为什么用 in-DOM 模板：EXE 必须双击即用，不能依赖 Node 构建链。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navRecommend: "Formula recommendation",
            navCompat: "Compatibility check",
            navLibrary: "Knowledge base",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            recTitle: "Recommend a formula",
            recSub: "Pick symptoms or describe them in your own words. The engine ranks 18 classical formulas with TF-IDF and then proves the combination is safe.",
            symptomPicker: "Symptoms",
            customText: "Or describe the pattern",
            customPlaceholder: "e.g. fever with severe chills, headache, no sweating",
            recommend: "Recommend",
            recommending: "Matching…",
            clear: "Clear",
            selected: "selected",
            privacy: "Runs offline. Every recommendation is checked against the eighteen incompatibilities and nineteen mutual restraints.",
            emptyRec: "No recommendation yet",
            emptyRecHint: "Select at least one symptom on the left, then press Recommend.",
            step1: "Choose symptoms",
            step2: "Read the ranked formulas",
            step3: "Check the compatibility proof",
            top3: "Top recommendations",
            score: "Score",
            coverage: "Coverage",
            matched: "Matched symptoms",
            effects: "Effects",
            indications: "Indications",
            composition: "Composition",
            herb: "Herb",
            dose: "Dose (g)",
            range: "Usual range",
            decoction: "Decoction & administration",
            modifications: "Classical modifications",
            cautions: "Cautions",
            compatSafe: "Compatibility passed",
            compatFail: "Incompatible combination",
            noConflict: "No classical conflict found in this formula.",
            checkedRules: "rules checked",
            viewDetail: "Open full detail",
            kgTitle: "Knowledge graph",
            kgSub: "Symptoms → formula → herbs, with conflict edges in red.",
            kgLegendSymptom: "Symptom",
            kgLegendFormula: "Formula",
            kgLegendHerb: "Herb",
            kgLegendConflict: "Conflict",
            scoreFormula: "Formula",
            kgConflicts: "conflicts inside this formula",
            formulaCount: "Formulas",
            herbCount: "Herbs",
            compatTitle: "Compatibility check",
            compatSub: "Select herbs (and optional doses). Every rule of the eighteen incompatibilities and nineteen mutual restraints is evaluated and shown as hit or miss.",
            searchHerb: "Search herb",
            addHerb: "Select herbs",
            chosen: "Selected herbs",
            noChosen: "No herb selected yet.",
            checkCompat: "Run Horn-clause check",
            checking: "Proving…",
            conflictPanel: "Conflicts",
            passed: "Passed",
            rule: "Rule",
            pair: "Herb pair",
            result: "Result",
            hit: "HIT",
            miss: "miss",
            proof: "Proof",
            doseWarnings: "Dose warnings",
            pregnancyWarnings: "Pregnancy / special cautions",
            riskNotes: "Risk notes",
            logicEngine: "Logic engine",
            facts: "facts",
            rulesLabel: "rules",
            unknownHerbs: "Unrecognised herbs",
            libraryTitle: "Formulas & herbs",
            librarySub: "18 classical formulas and 74 herbs with properties, doses, actions and cautions.",
            tabFormulas: "Formulas",
            tabHerbs: "Herbs",
            source: "Source",
            symptoms: "Symptoms",
            details: "Details",
            nature: "Nature",
            flavor: "Flavour",
            meridian: "Meridians",
            actions: "Actions",
            herbCautions: "Cautions",
            historyTitle: "History",
            historySub: "Recommendations you ran with this account.",
            noHistory: "Nothing here yet.",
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
            feedback: "Feedback",
            rating: "Rating",
            commentLabel: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Practitioner",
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
            authTitle: "Recommend formulas, then prove the combination is safe.",
            authSub: "A knowledge graph of symptoms, formulas and herbs, TF-IDF ranking, and a Prolog-style Horn-clause checker for the classical incompatibilities.",
            authPoint1: "18 formulas, 74 herbs, 30 symptoms in one knowledge graph",
            authPoint2: "Backward chaining proves every conflict, rule by rule",
            authPoint3: "Dose ranges, decoction notes and risk warnings",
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
            guestNote: "Sign in to save your recommendation history",
            methodTitle: "AI methods used",
            about: "About this build",
            createdAt: "Created",
            required: "Please select at least one symptom or type some text",
            saved: "Saved",
            loading: "Loading…",
            noFormulas: "Knowledge base not loaded",
            disclaimer: "Classical references only — not a personal prescription. Consult a licensed TCM physician.",
            selectAll: "Select all",
            clearAll: "Clear all",
            herbsSelected: "herbs selected",
            noneSelected: "none",
            remove: "Remove",
            emptyCompat: "No compatibility check yet",
            emptyCompatHint: "Select herbs on the left and run the Horn-clause check.",
            passedHint: "All selected herbs pass the classical pair rules.",
            failHint: "Remove or replace the conflicting herbs before dispensing.",
            detailClose: "Close",
            unknownHint: "These names are not in the dictionary.",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navRecommend: "方剂推荐",
            navCompat: "配伍禁忌核查",
            navLibrary: "知识库",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            recTitle: "推荐方剂",
            recSub: "勾选症状或用一句话描述，引擎用 TF-IDF 为 18 首经典方剂排序，再逐条证明配伍是否安全。",
            symptomPicker: "症状选择",
            customText: "或用一句话描述证候",
            customPlaceholder: "例如：发热恶寒、头痛、无汗而喘",
            recommend: "开始推荐",
            recommending: "匹配中…",
            clear: "清空",
            selected: "已选",
            privacy: "全程离线；每首推荐方都会做十八反 / 十九畏核查。",
            emptyRec: "还没有推荐结果",
            emptyRecHint: "在左侧至少勾选一个症状，然后点击“开始推荐”。",
            step1: "选择症状",
            step2: "查看排序结果",
            step3: "核对配伍证明",
            top3: "推荐前三",
            score: "综合分",
            coverage: "症状覆盖率",
            matched: "命中症状",
            effects: "功效",
            indications: "主治",
            composition: "组成",
            herb: "药材",
            dose: "剂量（克）",
            range: "常用范围",
            decoction: "煎服方法",
            modifications: "经典加减",
            cautions: "注意事项",
            compatSafe: "配伍通过",
            compatFail: "存在配伍禁忌",
            noConflict: "本方未发现古典配伍禁忌。",
            checkedRules: "条规则已核查",
            viewDetail: "查看完整详情",
            kgTitle: "知识图谱",
            kgSub: "症状 → 方剂 → 药材，禁忌关系用红色虚线表示。",
            kgLegendSymptom: "症状",
            kgLegendFormula: "方剂",
            kgLegendHerb: "药材",
            kgLegendConflict: "禁忌",
            scoreFormula: "方剂",
            kgConflicts: "本方内部禁忌数",
            formulaCount: "方剂数",
            herbCount: "药材数",
            compatTitle: "配伍禁忌核查",
            compatSub: "选择药材（可填剂量），逐条评估十八反与十九畏，并显示每条规则是命中还是未命中。",
            searchHerb: "搜索药材",
            addHerb: "选择药材",
            chosen: "已选药材",
            noChosen: "还没有选择药材。",
            checkCompat: "运行 Horn 子句推理",
            checking: "推理中…",
            conflictPanel: "冲突项",
            passed: "通过",
            rule: "规则",
            pair: "药材对",
            result: "结果",
            hit: "命中",
            miss: "未命中",
            proof: "证明",
            doseWarnings: "剂量提示",
            pregnancyWarnings: "妊娠 / 特殊人群提示",
            riskNotes: "风险提示",
            logicEngine: "逻辑引擎",
            facts: "条事实",
            rulesLabel: "条规则",
            unknownHerbs: "未识别的药材",
            libraryTitle: "方剂与药材",
            librarySub: "18 首经典方剂与 74 味药材，含性味归经、剂量、功效与注意事项。",
            tabFormulas: "方剂",
            tabHerbs: "药材",
            source: "出处",
            symptoms: "主治症状",
            details: "详情",
            nature: "四气",
            flavor: "五味",
            meridian: "归经",
            actions: "功效",
            herbCautions: "注意事项",
            historyTitle: "历史记录",
            historySub: "本账号执行过的推荐记录。",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已下线。",
            feedback: "体验反馈",
            rating: "评分",
            commentLabel: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "中医师",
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
            authTitle: "推荐方剂，并证明配伍安全。",
            authSub: "症状 / 方剂 / 药材构成知识图谱，TF-IDF 负责排序，Prolog 式 Horn 子句推理逐条证明古典配伍禁忌。",
            authPoint1: "18 首方剂、74 味药材、30 个症状组成知识图谱",
            authPoint2: "反向链逐条证明冲突，而不是黑箱提示",
            authPoint3: "剂量范围、煎服提示与风险警示",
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
            guestNote: "登录后可保存推荐历史",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            createdAt: "创建于",
            required: "请至少选择一个症状或输入一些文字",
            saved: "已保存",
            loading: "加载中…",
            noFormulas: "知识库尚未加载",
            disclaimer: "古典条文仅供参考，不构成个体化处方；请由执业中医师辨证施治。",
            selectAll: "全选",
            clearAll: "清空",
            herbsSelected: "味药材已选",
            noneSelected: "未选",
            remove: "移除",
            emptyCompat: "还没有核查结果",
            emptyCompatHint: "在左侧选择药材，然后运行 Horn 子句推理。",
            passedHint: "所选药材全部通过古典药对规则。",
            failHint: "请剔除或替换冲突药材后再调配。",
            detailClose: "关闭",
            unknownHint: "以下名称不在词典中。",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                       // 创建应用
        setup() {                                                                   // 组合式 API
            // ---------------- 基础状态
            const meta = ref({
                name_en: "TCM Prescription Checker",
                name_zh: "中医药方推荐与禁忌核查",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17837,
                version: "1.0.0",
                accent: "#b45309",
                accent2: "#16a34a"
            });  // 元信息
            const lang = ref(UI.getLang("en"));                                        // 语言
            const theme = ref(UI.getTheme());                                          // 主题
            const user = ref(null);                                                    // 用户
            const page = ref("recommend");                                             // 当前页
            const authMode = ref("login");                                             // 登录模式
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                               // 请求中

            // ---------------- 知识库状态
            const formulas = ref([]);                                                  // 方剂
            const herbs = ref([]);                                                     // 药材
            const allSymptoms = ref([]);                                               // 症状词典
            const libraryTab = ref("formulas");                                        // 知识库标签
            const herbQuery = ref("");                                                 // 药材搜索

            // ---------------- 推荐状态
            const selectedSymptoms = ref([]);                                          // 已选症状 id
            const customText = ref("");                                                // 自由文本
            const recResult = ref(null);                                               // 推荐结果
            const recBusy = ref(false);                                                // 推荐中
            const recError = ref("");                                                  // 错误
            const selectedFormula = ref("");                                           // 当前图谱方剂

            // ---------------- 知识图谱状态
            const kgData = ref(null);                                                  // 图谱数据
            const kgBusy = ref(false);                                                 // 图谱加载中

            // ---------------- 配伍核查状态
            const chosenHerbs = ref([]);                                               // [{key, dose}]
            const compatResult = ref(null);                                            // 核查结果
            const compatBusy = ref(false);                                             // 核查中
            const compatError = ref("");                                               // 错误

            // ---------------- 管理状态
            const history = ref([]);                                                   // 历史
            const users = ref([]);                                                     // 用户
            const userStats = ref({});                                                 // 用户统计
            const audit = ref([]);                                                     // 审计
            const stats = ref(null);                                                   // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});           // 改密
            const feedback = reactive({rating: 5, comment: ""});                      // 反馈

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? zh : en;
            };  // 双语二选一
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });  // 管理员
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    recommend: "recTitle",
                    compat: "compatTitle",
                    library: "libraryTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats",
                };
                return t(map[page.value] || "recTitle");                                  // 返回
            });
            const navGroups = computed(function () {                                    // 导航
                const groups = [
                    {
                        label: t("navRecommend"),                                              // 分组名
                        items: [
                            {id: "recommend", icon: "✦", key: "navRecommend"},                 // 推荐
                            {id: "compat", icon: "⚖", key: "navCompat"},                       // 配伍
                            {id: "library", icon: "◫", key: "navLibrary"},                     // 知识库
                            {id: "history", icon: "◷", key: "navHistory"},                     // 历史
                        ],
                    },
                ];
                if (isAdmin.value) {                                                      // 管理端
                    groups.push({
                        label: t("navAdmin"),
                        items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const filteredHerbs = computed(function () {                                // 搜索结果
                const q = herbQuery.value.trim().toLowerCase();                            // 关键词
                if (!q) {
                    return herbs.value;
                }                                            // 无关键词
                return herbs.value.filter(function (h) {                                   // 过滤
                    return h.zh.indexOf(q) >= 0 || h.en.toLowerCase().indexOf(q) >= 0 || h.key.indexOf(q) >= 0;  // 三字段匹配
                });
            });
            const chosenHerbObjects = computed(function () {                            // 已选药材详情
                return chosenHerbs.value.map(function (item) {                             // 映射
                    const herb = herbs.value.find(function (h) {
                        return h.key === item.key;
                    });  // 查词典
                    return herb ? Object.assign({}, herb, {doseInput: item.dose}) : null;   // 合并剂量
                }).filter(function (x) {
                    return !!x;
                });                                  // 过滤空
            });
            const kgSvg = computed(function () {                                        // 分层图谱 SVG
                const graph = kgData.value;                                               // 数据
                if (!graph || !graph.nodes || !graph.nodes.length) {
                    return "";
                }          // 无数据
                const width = graph.width || 760, height = graph.height || 620;            // 画布
                const map = {};                                                           // id -> 节点
                graph.nodes.forEach(function (n) {
                    map[n.id] = n;
                });                      // 建索引
                let out = "";                                                             // SVG 片段
                graph.edges.forEach(function (e) {                                         // 遍历边
                    const s = map[e.s], o = map[e.o];                                        // 端点
                    if (!s || !o) {
                        return;
                    }                                               // 缺端点
                    const conflict = e.kind === "conflict";                                  // 是否禁忌边
                    out += '<line x1="' + s.x + '" y1="' + s.y + '" x2="' + o.x + '" y2="' + o.y + '"' +
                        ' stroke="' + (conflict ? "var(--danger)" : "var(--line)") + '"' +
                        ' stroke-width="' + (conflict ? 1.8 : 1.1) + '"' +
                        (conflict ? ' stroke-dasharray="5 4"' : "") + "/>";                // 画线
                });
                graph.nodes.forEach(function (n) {                                         // 遍历节点
                    const label = lang.value === "zh" ? n.label_zh : n.label_en;             // 显示名
                    const text = String(label || "").slice(0, 18);                          // 截断
                    const fill = n.type === "formula" ? "var(--accent)" : (n.type === "symptom" ? "var(--surface-3)" : "var(--surface-2)");  // 填充
                    const color = n.type === "formula" ? "#fff" : "var(--text)";             // 字色
                    const w = n.type === "formula" ? 150 : 108;                              // 宽度
                    const h = n.type === "formula" ? 36 : 28;                                // 高度
                    out += '<g><rect x="' + (n.x - w / 2) + '" y="' + (n.y - h / 2) + '" width="' + w + '" height="' + h +
                        '" rx="8" fill="' + fill + '" stroke="var(--line)"/>' +
                        '<text x="' + n.x + '" y="' + (n.y + 4) + '" text-anchor="middle" style="fill:' + color + ';font-size:11px">' +
                        UI.escape(text) + "</text></g>";                                  // 画节点
                });
                return '<svg class="chart kg" viewBox="0 0 ' + width + " " + height + '" role="img">' + out + "</svg>";  // 返回
            });

            // ---------------- 通用
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 持久化
                document.documentElement.setAttribute("lang", lang.value);                 // html lang
            }

            function toggleTheme() {                                                    // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                   // 取反
                UI.setTheme(theme.value);                                                 // 应用
            }

            function go(target) {                                                       // 页面跳转
                page.value = target;                                                      // 设置页
                if (target === "history") {
                    loadHistory();
                }                               // 历史
                if (target === "users") {
                    loadUsers();
                }                                   // 用户
                if (target === "audit") {
                    loadAudit();
                }                                   // 审计
                if (target === "stats") {
                    loadStats();
                }                                   // 统计
                if (target === "library") {
                    loadLibrary();
                }                               // 知识库
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                if (!authForm.username.trim()) {                                          // 校验
                    UI.toast(t("required"), "warn");                                        // 提示
                    return;                                                                 // 结束
                }
                authBusy.value = true;                                                    // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"
                        ? {username: authForm.username, password: authForm.password}        // 登录体
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };  // 注册体
                    const data = await UI.post(path, body);                                 // 请求
                    UI.setToken(data.token);                                                // 令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    authBusy.value = false;                                                 // 解除
                }
            }

            async function afterLogin(userData) {                                       // 登录后
                user.value = userData;                                                    // 用户
                page.value = "recommend";                                                 // 主功能
                await loadLibrary();                                                      // 拉知识库
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                page.value = "recommend";                                                 // 回主功能
            }

            function handleUnauthorized() {                                             // 401
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 提示
            }

            // ---------------- 知识库
            async function loadLibrary() {                                              // 拉方剂 / 药材 / 症状
                try {
                    if (!formulas.value.length) {                                           // 方剂只拉一次
                        const data = await UI.get("/api/engine/formulas");                     // 请求
                        formulas.value = data.formulas;                                       // 方剂
                        allSymptoms.value = data.symptoms || [];                              // 症状词典
                        if (!selectedFormula.value && data.formulas.length) {                  // 默认选中第一首
                            selectedFormula.value = data.formulas[0].key;                        // 设置
                        }
                    }
                    if (!herbs.value.length) {                                              // 药材只拉一次
                        const data = await UI.get("/api/engine/herbs");                        // 请求
                        herbs.value = data.herbs;                                             // 药材
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadKG(key) {                                                // 拉取子图
                kgBusy.value = true;                                                      // 忙碌
                try {
                    const data = await UI.get("/api/engine/kg?formula=" + encodeURIComponent(key || selectedFormula.value));  // 请求
                    kgData.value = data;                                                    // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
                finally {
                    kgBusy.value = false;
                }                                         // 解除
            }

            // ---------------- 推荐
            function toggleSymptom(id) {                                                // 勾选 / 取消症状
                const index = selectedSymptoms.value.indexOf(id);                          // 查找
                if (index >= 0) {
                    selectedSymptoms.value.splice(index, 1);
                }               // 取消
                else {
                    selectedSymptoms.value.push(id);
                }                                  // 勾选
            }

            function selectAllSymptoms() {                                              // 全选
                selectedSymptoms.value = allSymptoms.value.map(function (s) {
                    return s.id;
                });  // 全部 id
            }

            function clearSymptoms() {                                                  // 清空
                selectedSymptoms.value = [];                                              // 清症状
                customText.value = "";                                                    // 清文本
                recResult.value = null;                                                   // 清结果
                recError.value = "";                                                      // 清错误
            }

            async function runRecommend() {                                             // 执行推荐
                recError.value = "";                                                      // 清错误
                if (!selectedSymptoms.value.length && !customText.value.trim()) {          // 校验
                    recError.value = t("required");                                         // 错误文案
                    UI.toast(t("required"), "warn");                                         // 提示
                    return;                                                                 // 结束
                }
                recBusy.value = true;                                                     // 忙碌
                try {
                    recResult.value = await UI.post("/api/engine/recommend", {               // 请求
                        symptoms: selectedSymptoms.value,                                     // 症状
                        text: customText.value,                                               // 文本
                    });
                    if (recResult.value.recommendations.length) {                            // 有推荐
                        selectedFormula.value = recResult.value.recommendations[0].key;         // 图谱跟随第一名
                        await loadKG(selectedFormula.value);                                   // 加载图谱
                    }
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    recBusy.value = false;                                                  // 解除
                }
            }

            function chooseFormula(key) {                                               // 切换图谱方剂
                selectedFormula.value = key;                                              // 设置
                loadKG(key);                                                              // 重新加载
            }

            function symptomName(id) {                                                  // 症状显示名
                const found = allSymptoms.value.find(function (s) {
                    return s.id === id;
                });  // 查找
                if (!found) {
                    return id;
                }                                                // 兜底
                return lang.value === "zh" ? found.zh : found.en;                          // 按语言
            }

            // ---------------- 方剂 / 药材详情弹窗
            function openFormula(key) {                                                 // 打开方剂详情
                const f = formulas.value.find(function (x) {
                    return x.key === key;
                });     // 查找
                if (!f) {
                    return;
                }                                                       // 未找到
                const rows = f.composition.map(function (c) {                              // 组成表
                    return '<tr><td>' + UI.escape(lang.value === "zh" ? c.zh : c.en) + '</td><td class="mono">' + c.dose + ' g</td>' +
                        '<td class="mono tiny">' + c.min + '–' + c.max + ' g</td></tr>';   // 行
                }).join("");                                                              // 合并
                const mods = f.modifications.map(function (m) {                            // 加减法
                    return '<li>' + UI.escape(lang.value === "zh" ? m.add_zh : m.add_en) + '</li>';  // 列表项
                }).join("");                                                              // 合并
                UI.modal({
                    title: (lang.value === "zh" ? f.zh : f.en) + " · " + f.source,          // 标题
                    wide: true,                                                             // 宽弹窗
                    html: '<p class="small">' + UI.escape(lang.value === "zh" ? f.indications_zh : f.indications_en) + "</p>" +
                        '<p class="small"><b>' + t("effects") + ":</b> " + UI.escape(lang.value === "zh" ? f.effects_zh : f.effects_en) + "</p>" +
                        '<table class="table"><thead><tr><th>' + t("herb") + "</th><th>" + t("dose") + "</th><th>" + t("range") + "</th></tr></thead><tbody>" + rows + "</tbody></table>" +
                        '<p class="small mt-12"><b>' + t("decoction") + ":</b> " + UI.escape(lang.value === "zh" ? f.decoction_zh : f.decoction_en) + "</p>" +
                        (mods ? '<p class="small"><b>' + t("modifications") + ":</b></p><ul class=\"small\">" + mods + "</ul>" : "") +
                        '<p class="small danger-text"><b>' + t("cautions") + ":</b> " + UI.escape(lang.value === "zh" ? f.cautions_zh : f.cautions_en) + "</p>",  // 正文
                    actions: [{id: "close", label: t("detailClose"), kind: "primary"}],     // 关闭
                });
            }

            function openHerb(key) {                                                    // 打开药材详情
                const h = herbs.value.find(function (x) {
                    return x.key === key;
                });         // 查找
                if (!h) {
                    return;
                }                                                       // 未找到
                UI.modal({
                    title: (lang.value === "zh" ? h.zh : h.en),                             // 标题
                    html: '<div class="kv">' +
                        "<dt>" + t("nature") + "</dt><dd>" + UI.escape(lang.value === "zh" ? h.nature_zh : h.nature_en) + "</dd>" +
                        "<dt>" + t("flavor") + "</dt><dd>" + UI.escape(lang.value === "zh" ? h.flavor_zh : h.flavor_en) + "</dd>" +
                        "<dt>" + t("meridian") + "</dt><dd>" + UI.escape(lang.value === "zh" ? h.meridian_zh : h.meridian_en) + "</dd>" +
                        "<dt>" + t("range") + "</dt><dd class=\"mono\">" + h.dose[0] + "–" + h.dose[1] + " g</dd>" +
                        "</div>" +
                        '<p class="small mt-12"><b>' + t("actions") + ":</b> " + UI.escape(lang.value === "zh" ? h.actions_zh : h.actions_en) + "</p>" +
                        '<p class="small danger-text"><b>' + t("herbCautions") + ":</b> " + UI.escape(lang.value === "zh" ? h.caution_zh : h.caution_en) + "</p>",  // 正文
                    actions: [{id: "close", label: t("detailClose"), kind: "primary"}],     // 关闭
                });
            }

            // ---------------- 配伍核查
            function isChosen(key) {                                                    // 是否已选
                return chosenHerbs.value.some(function (h) {
                    return h.key === key;
                });     // 查找
            }

            function toggleHerb(key) {                                                  // 勾选 / 取消药材
                const index = chosenHerbs.value.findIndex(function (h) {
                    return h.key === key;
                });  // 查找
                if (index >= 0) {
                    chosenHerbs.value.splice(index, 1);
                }                     // 取消
                else {
                    chosenHerbs.value.push({key: key, dose: null});
                }                  // 勾选（剂量留空）
            }

            function removeHerb(key) {                                                  // 移除已选
                chosenHerbs.value = chosenHerbs.value.filter(function (h) {
                    return h.key !== key;
                });  // 过滤
            }

            function doseOf(key) {                                                      // 读取某味药的已填剂量
                const found = chosenHerbs.value.find(function (h) {
                    return h.key === key;
                });  // 查找
                return found ? found.dose : null;                                          // 返回剂量
            }

            function setDose(key, raw) {                                                // 写入剂量（空串转为 null）
                const found = chosenHerbs.value.find(function (h) {
                    return h.key === key;
                });  // 查找
                if (!found) {
                    return;
                }                                                    // 未选则忽略
                found.dose = raw === "" ? null : Number(raw);                              // 转数字
            }

            function selectAllHerbs() {                                                 // 全选当前搜索结果
                filteredHerbs.value.forEach(function (h) {                                 // 遍历
                    if (!isChosen(h.key)) {
                        chosenHerbs.value.push({key: h.key, dose: null});
                    }  // 未选则加入
                });
            }

            function clearHerbs() {                                                     // 清空
                chosenHerbs.value = [];                                                   // 清选
                compatResult.value = null;                                                // 清结果
                compatError.value = "";                                                   // 清错误
            }

            async function runCompat() {                                                // 执行核查
                compatError.value = "";                                                   // 清错误
                if (!chosenHerbs.value.length) {                                          // 校验
                    compatError.value = t("noChosen");                                      // 提示
                    UI.toast(t("noChosen"), "warn");                                         // 轻提示
                    return;                                                                 // 结束
                }
                compatBusy.value = true;                                                  // 忙碌
                try {
                    compatResult.value = await UI.post("/api/engine/compatibility", {        // 请求
                        herbs: chosenHerbs.value.map(function (h) {                            // 转成接口格式
                            return {name: h.key, dose: h.dose};                               // 名称与剂量
                        }),
                    });
                    compatResult.value.herbCount = chosenHerbs.value.length;                  // 记录数量
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    compatBusy.value = false;                                               // 解除
                }
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/records?kind=tcm_recommend");            // 请求
                    history.value = data;                                                   // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteRecord(item) {                                          // 删除
                const ok = await UI.confirm(t("delete"), "#" + item.id + "?");             // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 请求
                    history.value = history.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 修改密码
                if (pwdForm.new_password.length < 6) {                                     // 校验
                    UI.toast(t("newPassword"), "warn");                                      // 提示
                    return;                                                                 // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(data.token);                                                 // 新令牌
                    pwdForm.old_password = "";                                               // 清表单
                    pwdForm.new_password = "";                                               // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function submitFeedback() {                                            // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                      // 提示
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
                }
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
                            id: "ok", label: t("createUser"), kind: "primary",                   // 确认
                            onClick: function (box) {                                            // 读取
                                payload.username = box.querySelector("#cu-name").value;             // 用户名
                                payload.password = box.querySelector("#cu-pass").value;             // 密码
                                payload.display_name = box.querySelector("#cu-display").value;       // 显示名
                                payload.role = box.querySelector("#cu-role").value;                 // 角色
                            },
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
                }
            }

            async function toggleActive(u) {                                             // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function resetUserPassword(u) {                                        // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");         // 输入
                if (!value) {
                    return;
                }                                                    // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value}); // 请求
                    UI.toast(t("saved"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteUser(u) {                                               // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));           // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadAudit() {                                                 // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function exportAudit() {                                               // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;                                                            // 地址
                    a.download = "audit.csv";                                                // 文件名
                    a.click();                                                               // 下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadStats() {                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function actionBars() {                                                      // 动作分布
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {          // 转换
                    return {label: a.action, value: a.c};                                  // 标签与值
                });
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                // 挂载
                UI.onUnauthorized = handleUnauthorized;                                    // 401 回调
                UI.setTheme(theme.value);                                                  // 主题
                document.documentElement.setAttribute("lang", lang.value);                  // 语言
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#b45309");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#16a34a");  // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 不阻塞登录 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效清掉
                } else {
                    await loadLibrary();                                                     // 游客也能浏览知识库
                }
            });

            function hexToSoft(hex) {                                                    // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(180,83,9,0.14)";
                }                                  // 默认
                const n = parseInt(m[1], 16);                                              // 数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回
            }

            // ---------------- 暴露
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                formulas, herbs, allSymptoms, libraryTab, herbQuery, filteredHerbs,        // 知识库
                selectedSymptoms, customText, recResult, recBusy, recError, selectedFormula, // 推荐
                kgData, kgBusy, kgSvg,                                                     // 图谱
                chosenHerbs, chosenHerbObjects, compatResult, compatBusy, compatError,     // 配伍
                history, users, userStats, audit, stats, pwdForm, feedback,                // 历史 / 管理
                navGroups, pageTitle, isAdmin, localText,                                  // 计算
                toggleLang, toggleTheme, go, initials,                                     // 工具
                submitAuth, logout, loadLibrary, loadKG, loadHistory, deleteRecord,        // 方法
                toggleSymptom, selectAllSymptoms, clearSymptoms, runRecommend, chooseFormula, symptomName,  // 推荐
                openFormula, openHerb, isChosen, toggleHerb, removeHerb, selectAllHerbs,   // 详情 / 药材
                doseOf, setDose,                                                           // 剂量输入
                clearHerbs, runCompat,                                                     // 配伍
                updatePassword, submitFeedback, loadUsers, createUser, toggleActive,       // 管理
                resetUserPassword, deleteUser, loadAudit, exportAudit, loadStats, actionBars, // 管理
            };                                                                           // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">TC</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Introduction to AI · Practice 07</div>
      </div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b></div></div>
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
      <div class="brand-mark">TC</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 07 · TCM checker</div>
      </div>
    </div>
    <div class="nav-group" v-for="group in navGroups" :key="group.label + group.items.length">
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
      <span class="chip">{{ user.username }}</span>
    </header>

    <main class="content">
      <!-- ================= 推荐 ================= -->
      <section v-if="page === 'recommend'" class="fade-in">
        <div class="page-head"><h2>{{ t('recTitle') }}</h2><p>{{ t('recSub') }}</p></div>
        <div class="rec-grid">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('symptomPicker') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="selectAllSymptoms">{{ t('selectAll') }}</button>
              <button class="btn sm ghost" @click="clearSymptoms">{{ t('clear') }}</button>
            </div>
            <div class="symptom-list">
              <button class="sym" v-for="s in allSymptoms" :key="s.id" :class="{ on: selectedSymptoms.indexOf(s.id) >= 0 }" @click="toggleSymptom(s.id)">
                {{ lang === 'zh' ? s.zh : s.en }}
              </button>
            </div>
            <div class="tiny faint mt-8">{{ selectedSymptoms.length }} {{ t('selected') }}</div>
            <div class="field mt-12">
              <label class="label">{{ t('customText') }}</label>
              <textarea class="editor" v-model="customText" :placeholder="t('customPlaceholder')"></textarea>
            </div>
            <div class="hint danger-text" v-if="recError">{{ recError }}</div>
            <div class="row wrap">
              <button class="btn primary" @click="runRecommend" :disabled="recBusy">{{ recBusy ? t('recommending') : t('recommend') }}</button>
              <span class="faint small">{{ t('privacy') }}</span>
            </div>
          </div>

          <div class="card result-col">
            <div class="empty" v-if="!recResult">
              <div class="big">✦</div>
              <div class="bold">{{ t('emptyRec') }}</div>
              <div class="small">{{ t('emptyRecHint') }}</div>
              <div class="col mt-16" style="width:100%;max-width:320px;text-align:left">
                <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
                <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
                <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
              </div>
            </div>
            <div v-else class="fade-in">
              <div class="card-title mb-8">{{ t('top3') }}</div>
              <div class="rec-card" v-for="(r, i) in recResult.recommendations" :key="r.key">
                <div class="between">
                  <div class="row">
                    <span class="rank">#{{ i + 1 }}</span>
                    <span class="bold">{{ lang === 'zh' ? r.zh : r.en }}</span>
                    <span class="tiny faint">{{ r.source }}</span>
                  </div>
                  <span class="chip" :class="r.compatibility.safe ? 'ok' : 'danger'">
                    {{ r.compatibility.safe ? t('compatSafe') : t('compatFail') }}
                  </span>
                </div>
                <div class="bar mt-8"><i :style="{ width: Math.round(r.score * 100) + '%' }"></i></div>
                <div class="row wrap tiny faint mt-8">
                  <span>{{ t('score') }} {{ r.score }}</span>
                  <span>{{ t('coverage') }} {{ Math.round(r.coverage * 100) }}%</span>
                  <span>{{ t('checkedRules') }} {{ r.compatibility.checked }}</span>
                </div>
                <div class="small mt-8"><b>{{ t('effects') }}:</b> {{ lang === 'zh' ? r.effects_zh : r.effects_en }}</div>
                <div class="small mt-8"><b>{{ t('matched') }}:</b>
                  <span class="chip accent" v-for="m in r.matched_symptoms" :key="m.id" style="margin-right:4px">{{ lang === 'zh' ? m.zh : m.en }}</span>
                  <span class="tiny faint" v-if="!r.matched_symptoms.length">—</span>
                </div>
                <div class="small muted mt-8">{{ (lang === 'zh' ? r.reasons_zh : r.reasons_en).join(' ') }}</div>

                <div class="table-wrap mt-8" v-if="r.key === selectedFormula">
                  <table class="table compact">
                    <thead><tr><th>{{ t('herb') }}</th><th>{{ t('dose') }}</th><th>{{ t('range') }}</th></tr></thead>
                    <tbody>
                      <tr v-for="c in r.composition" :key="c.key">
                        <td>{{ lang === 'zh' ? c.zh : c.en }}</td>
                        <td class="mono" :class="c.over ? 'danger-text' : ''">{{ c.dose }}</td>
                        <td class="mono tiny faint">{{ c.min }}–{{ c.max }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div class="small muted mt-8" v-if="r.key === selectedFormula"><b>{{ t('decoction') }}:</b> {{ lang === 'zh' ? r.decoction_zh : r.decoction_en }}</div>
                <div class="small danger-text mt-8" v-if="r.key === selectedFormula"><b>{{ t('cautions') }}:</b> {{ lang === 'zh' ? r.cautions_zh : r.cautions_en }}</div>
                <div class="row wrap mt-8">
                  <button class="btn sm" @click="chooseFormula(r.key)">{{ t('viewDetail') }}</button>
                  <button class="btn sm ghost" @click="openFormula(r.key)">{{ t('details') }}</button>
                </div>
              </div>

              <div class="divider"></div>
              <div class="between mb-8">
                <div class="card-title">{{ t('kgTitle') }}</div>
                <select class="select" style="width:220px" v-model="selectedFormula" @change="loadKG(selectedFormula)">
                  <option v-for="f in formulas" :key="f.key" :value="f.key">{{ lang === 'zh' ? f.zh : f.en }}</option>
                </select>
              </div>
              <div class="small muted">{{ t('kgSub') }}</div>
              <div class="mt-8" v-html="kgSvg"></div>
              <div class="legend">
                <span><i style="background:var(--surface-3)"></i>{{ t('kgLegendSymptom') }}</span>
                <span><i style="background:var(--accent)"></i>{{ t('kgLegendFormula') }}</span>
                <span><i style="background:var(--surface-2)"></i>{{ t('kgLegendHerb') }}</span>
                <span><i style="background:var(--danger)"></i>{{ t('kgLegendConflict') }}</span>
              </div>
              <div class="disclaimer mt-12">{{ t('disclaimer') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 配伍核查 ================= -->
      <section v-if="page === 'compat'" class="fade-in">
        <div class="page-head"><h2>{{ t('compatTitle') }}</h2><p>{{ t('compatSub') }}</p></div>
        <div class="compat-grid">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('addHerb') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="selectAllHerbs">{{ t('selectAll') }}</button>
              <button class="btn sm ghost" @click="clearHerbs">{{ t('clearAll') }}</button>
            </div>
            <input class="input mb-8" v-model="herbQuery" :placeholder="t('searchHerb')" />
            <div class="herb-list">
              <label class="herb-option" v-for="h in filteredHerbs" :key="h.key" :class="{ on: isChosen(h.key) }">
                <input type="checkbox" :checked="isChosen(h.key)" @change="toggleHerb(h.key)" />
                <span>{{ lang === 'zh' ? h.zh : h.en }}</span>
                <span class="tiny faint mono">{{ h.key }}</span>
              </label>
            </div>
            <div class="divider"></div>
            <div class="between mb-8">
              <div class="card-title">{{ t('chosen') }}</div>
              <span class="chip">{{ chosenHerbs.length }} {{ t('herbsSelected') }}</span>
            </div>
            <div class="empty" v-if="!chosenHerbs.length"><div class="small">{{ t('noChosen') }}</div></div>
            <div class="chosen-row" v-for="h in chosenHerbObjects" :key="h.key">
              <div>
                <div class="bold small">{{ lang === 'zh' ? h.zh : h.en }}</div>
                <div class="tiny faint">{{ t('range') }} {{ h.dose[0] }}–{{ h.dose[1] }} g</div>
              </div>
              <div class="row">
                <input class="input" type="number" min="0" step="0.5" style="width:92px"
                       :value="doseOf(h.key)"
                       @input="setDose(h.key, $event.target.value)"
                       :placeholder="t('dose')" />
                <button class="btn sm ghost" @click="removeHerb(h.key)">{{ t('remove') }}</button>
              </div>
            </div>
            <div class="hint danger-text" v-if="compatError">{{ compatError }}</div>
            <div class="row mt-12">
              <button class="btn primary" @click="runCompat" :disabled="compatBusy">{{ compatBusy ? t('checking') : t('checkCompat') }}</button>
            </div>
          </div>

          <div class="card result-col">
            <div class="empty" v-if="!compatResult">
              <div class="big">⚖</div>
              <div class="bold">{{ t('emptyCompat') }}</div>
              <div class="small">{{ t('emptyCompatHint') }}</div>
            </div>
            <div v-else class="fade-in">
              <div class="verdict" :class="compatResult.safe ? 'ok' : 'danger'">
                <div class="bold">{{ compatResult.safe ? t('compatSafe') : t('compatFail') }}</div>
                <div class="small mt-8">{{ compatResult.safe ? t('passedHint') : t('failHint') }}</div>
                <div class="row wrap mt-8">
                  <span class="chip">{{ compatResult.checked_rules }} {{ t('checkedRules') }}</span>
                  <span class="chip">{{ t('logicEngine') }}: {{ compatResult.logic.engine }}</span>
                  <span class="chip">{{ compatResult.logic.facts }} {{ t('facts') }} · {{ compatResult.logic.rules }} {{ t('rulesLabel') }}</span>
                </div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('conflictPanel') }}</div>
              <div class="small faint" v-if="!compatResult.conflicts.length">{{ t('noConflict') }}</div>
              <div class="small danger-text" v-if="compatResult.conflicts.length">{{ t('failHint') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('rule') }}</div>
              <table class="table compact">
                <thead><tr><th>{{ t('pair') }}</th><th>{{ t('result') }}</th><th>{{ t('proof') }}</th></tr></thead>
                <tbody>
                  <tr v-for="(c, i) in compatResult.checks" :key="i" :class="{ 'row-hit': c.hit }">
                    <td>{{ c.a }} + {{ c.b }}</td>
                    <td>
                      <span class="chip" :class="c.hit ? 'danger' : ''">{{ c.hit ? t('hit') : t('miss') }}</span>
                      <span class="tiny faint">{{ lang === 'zh' ? c.type_zh : c.type_en }}</span>
                    </td>
                    <td class="small muted">{{ lang === 'zh' ? c.reason_zh : c.reason }}</td>
                  </tr>
                </tbody>
              </table>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('chosen') }}</div>
              <table class="table compact">
                <thead><tr><th>{{ t('herb') }}</th><th>{{ t('nature') }}</th><th>{{ t('range') }}</th><th>{{ t('actions') }}</th></tr></thead>
                <tbody>
                  <tr v-for="h in compatResult.herbs" :key="h.key">
                    <td class="bold">{{ lang === 'zh' ? h.zh : h.en }}</td>
                    <td>{{ lang === 'zh' ? h.nature_zh : h.nature_en }}</td>
                    <td class="mono tiny">{{ h.range[0] }}–{{ h.range[1] }} g</td>
                    <td class="small muted">{{ lang === 'zh' ? h.actions_zh : h.actions_en }}</td>
                  </tr>
                </tbody>
              </table>

              <div class="mt-12" v-if="compatResult.dose_warnings.length">
                <div class="card-title mb-8">{{ t('doseWarnings') }}</div>
                <div class="warn-line" v-for="(w, i) in compatResult.dose_warnings" :key="i">{{ lang === 'zh' ? w.text_zh : w.text_en }}</div>
              </div>
              <div class="mt-12" v-if="compatResult.pregnancy_warnings.length">
                <div class="card-title mb-8">{{ t('pregnancyWarnings') }}</div>
                <div class="warn-line" v-for="(w, i) in compatResult.pregnancy_warnings" :key="i">
                  <b>{{ lang === 'zh' ? w.zh : w.en }}:</b> {{ lang === 'zh' ? w.text_zh : w.text_en }}
                </div>
              </div>
              <div class="mt-12" v-if="compatResult.unknown.length">
                <div class="card-title mb-8">{{ t('unknownHerbs') }}</div>
                <div class="small muted">{{ compatResult.unknown.join(' · ') }}</div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('riskNotes') }}</div>
              <div class="small muted" v-for="(r, i) in compatResult.risk_en" :key="i">• {{ lang === 'zh' ? compatResult.risk_zh[i] : r }}</div>
              <div class="disclaimer mt-12">{{ t('disclaimer') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 知识库 ================= -->
      <section v-if="page === 'library'" class="fade-in">
        <div class="page-head"><h2>{{ t('libraryTitle') }}</h2><p>{{ t('librarySub') }}</p></div>
        <div class="between mb-16">
          <div class="seg">
            <button :class="{ on: libraryTab === 'formulas' }" @click="libraryTab = 'formulas'">{{ t('tabFormulas') }} · {{ formulas.length }}</button>
            <button :class="{ on: libraryTab === 'herbs' }" @click="libraryTab = 'herbs'">{{ t('tabHerbs') }} · {{ herbs.length }}</button>
          </div>
          <input class="input" style="max-width:260px" v-model="herbQuery" :placeholder="t('searchHerb')" v-if="libraryTab === 'herbs'" />
        </div>

        <div class="grid cols-3" v-if="libraryTab === 'formulas'">
          <div class="card formula-card" v-for="f in formulas" :key="f.key" @click="openFormula(f.key)">
            <div class="between">
              <div class="bold">{{ lang === 'zh' ? f.zh : f.en }}</div>
              <span class="chip">{{ f.composition.length }} {{ t('herb') }}</span>
            </div>
            <div class="tiny faint mt-8">{{ f.source }}</div>
            <div class="small muted mt-8">{{ lang === 'zh' ? f.effects_zh : f.effects_en }}</div>
            <div class="tag-list mt-8">
              <span class="chip" v-for="s in f.symptoms" :key="s.id">{{ lang === 'zh' ? s.zh : s.en }}</span>
            </div>
          </div>
          <div class="card" v-if="!formulas.length"><div class="empty"><div class="small">{{ t('noFormulas') }}</div></div></div>
        </div>

        <div class="card flush" v-else>
          <table class="table">
            <thead><tr><th>{{ t('herb') }}</th><th>{{ t('nature') }}</th><th>{{ t('flavor') }}</th><th>{{ t('meridian') }}</th><th>{{ t('range') }}</th><th>{{ t('actions') }}</th></tr></thead>
            <tbody>
              <tr v-for="h in filteredHerbs" :key="h.key" style="cursor:pointer" @click="openHerb(h.key)">
                <td class="bold">{{ lang === 'zh' ? h.zh : h.en }}<div class="tiny faint mono">{{ h.key }}</div></td>
                <td>{{ lang === 'zh' ? h.nature_zh : h.nature_en }}</td>
                <td>{{ lang === 'zh' ? h.flavor_zh : h.flavor_en }}</td>
                <td class="small">{{ lang === 'zh' ? h.meridian_zh : h.meridian_en }}</td>
                <td class="mono tiny">{{ h.dose[0] }}–{{ h.dose[1] }} g</td>
                <td class="small muted">{{ lang === 'zh' ? h.actions_zh : h.actions_en }}</td>
              </tr>
            </tbody>
          </table>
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
                <div class="t">{{ UI.fmtDate(h.created_at) }} · {{ (h.payload.symptoms || []).length }} {{ t('symptomPicker') }}</div>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
              </div>
              <div class="small mt-8">
                <span class="chip" v-for="s in (h.payload.symptoms || [])" :key="s" style="margin-right:4px">{{ symptomName(s) }}</span>
              </div>
              <div class="tiny faint mt-8" v-if="h.payload.text">{{ h.payload.text }}</div>
              <div class="small mono mt-8">
                <span v-for="(top, i) in (h.payload.top || [])" :key="i">#{{ i + 1 }} {{ top.key }} ({{ top.score }})&nbsp;&nbsp;</span>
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
              <div class="seg">
                <button :class="{ on: lang === 'en' }" @click="lang !== 'en' && toggleLang()">English</button>
                <button :class="{ on: lang === 'zh' }" @click="lang !== 'zh' && toggleLang()">中文</button>
              </div>
            </div>
            <div class="between mb-16">
              <span class="small muted">{{ t('theme') }}</span>
              <div class="seg">
                <button :class="{ on: theme === 'dark' }" @click="theme !== 'dark' && toggleTheme()">{{ t('dark') }}</button>
                <button :class="{ on: theme === 'light' }" @click="theme !== 'light' && toggleTheme()">{{ t('light') }}</button>
              </div>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('feedback') }}</div>
            <div class="row mb-8">
              <button class="icon-btn" v-for="n in 5" :key="n" @click="feedback.rating = n" :style="{ color: n <= feedback.rating ? 'var(--warn)' : 'var(--faint)', fontSize: '18px' }">★</button>
            </div>
            <textarea class="textarea" v-model="feedback.comment" :placeholder="t('commentLabel')"></textarea>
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
                <td>
                  <div class="user-cell">
                    <div class="user-avatar">{{ initials(u.display_name) }}</div>
                    <div><div class="bold">{{ u.display_name }}</div><div class="tiny faint mono">{{ u.username }}</div></div>
                  </div>
                </td>
                <td><span class="chip" :class="u.role === 'admin' ? 'accent' : ''">{{ u.role === 'admin' ? t('adminRole') : t('userRole') }}</span></td>
                <td><span class="chip" :class="u.active ? 'ok' : 'danger'">{{ u.active ? t('active') : t('inactive') }}</span></td>
                <td class="small faint">{{ u.created_at }}</td>
                <td class="right">
                  <div class="actions">
                    <button class="btn sm ghost" @click="toggleActive(u)">{{ u.active ? t('inactive') : t('active') }}</button>
                    <button class="btn sm ghost" @click="resetUserPassword(u)">{{ t('resetPwd') }}</button>
                    <button class="btn sm danger" @click="deleteUser(u)">{{ t('deleteUser') }}</button>
                  </div>
                </td>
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
    });                                                                           // 应用配置结束

    app.mount("#app");                                                            // 挂载
})();                                                                            // IIFE 结束
