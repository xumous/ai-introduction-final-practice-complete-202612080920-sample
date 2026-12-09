// app.js —— 多语言实时旅游翻译官前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面：翻译台（单句 + 双向对话）/ 短语本 / 历史 / 设置 / 管理端（用户、审计、统计）。
// 语音：浏览器 SpeechRecognition 负责听，speechSynthesis 负责念；两者不可用时给出明确提示，
//       不会出现“按钮点了没反应”的假交互。
// 可视化：四语对齐用 UI.heatmap（源 token × 目标 token 的 softmax 注意力权重）。

(function () {                                                                   // IIFE 隔离
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构 API

    // ---------------------------------------------------------------- 双语字典
    const T = {
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navTranslate: "Translate",
            navPhrasebook: "Phrasebook",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            title: "Speak, translate, answer back",
            sub: "Chinese, English, Japanese and Korean — phrase memory first, dictionary fallback, attention alignment on top.",
            from: "From",
            to: "To",
            auto: "Detect automatically",
            swap: "Swap",
            clear: "Clear",
            copy: "Copy",
            inputPlaceholder: "Type a sentence, e.g. 请给我看一下菜单",
            partnerPlaceholder: "What did they answer? Type it here",
            translate: "Translate",
            translating: "Translating…",
            result: "Translation",
            detected: "Detected",
            confidence: "Confidence",
            method: "Method",
            phraseMethod: "Phrase memory",
            dictMethod: "Dictionary",
            mixedMethod: "Mixed",
            unknownWords: "Words outside the dictionary",
            sentences: "Sentence by sentence",
            alignment: "Token alignment (attention)",
            alignmentHint: "Rows are source tokens, columns are target tokens. Brighter cells are stronger attention weights produced by softmax over dictionary anchors, a positional kernel and character similarity.",
            sourceTokens: "Source tokens",
            targetTokens: "Target tokens",
            phraseHit: "Phrase matched",
            single: "Single sentence",
            dialog: "Two-way dialogue",
            dialogHint: "You speak your language, the partner answers in theirs — both directions are translated and kept in the conversation.",
            yourTurn: "You",
            partnerTurn: "Partner",
            send: "Send",
            listen: "Speak",
            speaking: "Listening…",
            speakOut: "Read aloud",
            micUnavailable: "Speech recognition is not available in this browser. Type the sentence instead.",
            speakUnavailable: "Speech synthesis is not available in this browser.",
            emptyInput: "Type something first.",
            phraseTitle: "Phrasebook",
            phraseSub: "120 ready-made travel sentences in four languages. Click one to load it into the translator.",
            allCats: "All",
            search: "Search phrases",
            use: "Use",
            noPhrases: "No phrase matches that filter.",
            historyTitle: "History",
            historySub: "Every translation is stored locally for this account.",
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
            passwordUpdated: "Password updated.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            feedback: "Feedback",
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            about: "About this build",
            methodTitle: "AI methods used",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts.",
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
            authTitle: "Say one sentence, get four languages back.",
            authSub: "120 travel phrases, an 88-entry dictionary, real language detection and an attention heatmap that shows how tokens line up.",
            authPoint1: "Phrase memory + dictionary MT",
            authPoint2: "Script-and-lexicon language detection",
            authPoint3: "Softmax attention alignment",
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
            guestNote: "Sign in to keep your history",
            createdAt: "Created",
            saved: "Saved",
            welcomeUser: "Signed in as",
            copyDone: "Copied to clipboard",
            swapDone: "Direction swapped",
            phraseCount: "phrases",
            dictCount: "dictionary entries",
            turnCount: "turns",
            resetChat: "Reset conversation",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navTranslate: "翻译台",
            navPhrasebook: "短语本",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            title: "说一句，翻过去再翻回来",
            sub: "中 / 英 / 日 / 韩 四语互译：短语记忆库优先，词典兜底，再给出注意力对齐。",
            from: "源语言",
            to: "目标语言",
            auto: "自动识别",
            swap: "互换",
            clear: "清空",
            copy: "复制",
            inputPlaceholder: "输入一句话，例如 请给我看一下菜单",
            partnerPlaceholder: "对方怎么回答的？在这里输入",
            translate: "翻译",
            translating: "翻译中…",
            result: "译文",
            detected: "识别为",
            confidence: "置信度",
            method: "方法",
            phraseMethod: "短语记忆库",
            dictMethod: "词典",
            mixedMethod: "混合",
            unknownWords: "词典外词汇",
            sentences: "逐句明细",
            alignment: "词对齐（注意力）",
            alignmentHint: "行是源语言 token，列是目标语言 token。颜色越亮表示注意力权重越大（由词典锚点、位置核与字形相似度经 softmax 得到）。",
            sourceTokens: "源 token",
            targetTokens: "目标 token",
            phraseHit: "命中短语",
            single: "单句翻译",
            dialog: "双向对话",
            dialogHint: "你说你的语言，对方用他的语言回答，两个方向都会被翻译并保留在对话里。",
            yourTurn: "你",
            partnerTurn: "对方",
            send: "发送",
            listen: "说话",
            speaking: "正在聆听…",
            speakOut: "朗读",
            micUnavailable: "当前浏览器不支持语音识别，请改用键盘输入。",
            speakUnavailable: "当前浏览器不支持语音合成。",
            emptyInput: "请先输入内容。",
            phraseTitle: "短语本",
            phraseSub: "120 条四语对照的旅行常用句，点击即可载入翻译台。",
            allCats: "全部",
            search: "搜索短语",
            use: "使用",
            noPhrases: "没有符合筛选条件的短语。",
            historyTitle: "历史记录",
            historySub: "每次翻译都会保存在当前账号下（本地数据库）。",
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
            passwordUpdated: "密码已更新。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            feedback: "体验反馈",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            about: "关于本应用",
            methodTitle: "用到的 AI 方法",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号。",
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
            authTitle: "说一句话，给你四种语言。",
            authSub: "120 条旅行短语、88 条词典、真实的语言识别，以及一张看出 token 如何对齐的注意力热力图。",
            authPoint1: "短语记忆库 + 词典机器翻译",
            authPoint2: "脚本与词典结合的语言识别",
            authPoint3: "softmax 注意力对齐",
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
            guestNote: "登录后可保存历史",
            createdAt: "创建于",
            saved: "已保存",
            welcomeUser: "当前登录",
            copyDone: "已复制到剪贴板",
            swapDone: "已互换方向",
            phraseCount: "条短语",
            dictCount: "条词典",
            turnCount: "轮对话",
            resetChat: "清空对话",
        },
    };

    // ---------------------------------------------------------------- 应用
    const app = createApp({
        setup() {
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Travel Translator",
                name_zh: "多语言实时旅游翻译官",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17842,
                version: "1.0.0",
                accent: "#3b82f6",
                accent2: "#f43f5e"
            });
            const lang = ref(UI.getLang("en"));                                         // 界面语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("translate");                                              // 当前页面
            const authMode = ref("login");                                              // 登录/注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证忙碌

            // ---------------- 翻译状态
            const languages = ref([]);                                                  // 支持的语言
            const categories = ref([]);                                                 // 短语分类
            const source = ref("zh");                                                   // 源语言
            const target = ref("en");                                                   // 目标语言
            const text = ref("请给我看一下菜单");                                          // 输入文本
            const result = ref(null);                                                   // 翻译结果
            const busy = ref(false);                                                    // 翻译中
            const mode = ref("single");                                                 // 单句 / 对话
            const bubbles = ref([]);                                                    // 对话气泡
            const partnerText = ref("");                                                // 对方回复输入
            const listening = ref(false);                                               // 是否在听
            const phraseTotal = ref(0);                                                 // 短语总数
            const dictTotal = ref(0);                                                   // 词典条数

            // ---------------- 短语本 / 历史 / 管理
            const phrases = ref([]);                                                    // 短语列表
            const phraseCat = ref("");                                                  // 分类过滤
            const phraseQuery = ref("");                                               // 搜索关键词
            const history = ref([]);                                                    // 历史
            const users = ref([]);                                                      // 用户
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈

            // ---------------- 工具
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? zh : en;
            }; // 二选一
            const isAdmin = computed(function () {
                return !!user.value && user.value.role === "admin";
            });
            const pageTitle = computed(function () {
                const map = {
                    translate: "title",
                    phrasebook: "phraseTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats"
                };
                return t(map[page.value] || "title");
            });
            const navGroups = computed(function () {
                const groups = [{
                    label: t("navTranslate"), items: [
                        {id: "translate", icon: "⇄", key: "navTranslate"},
                        {id: "phrasebook", icon: "❝", key: "navPhrasebook"},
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
                return groups;
            });
            const langName = function (id) {                                            // 语言显示名
                const found = languages.value.find(function (l) {
                    return l.id === id;
                });  // 查找
                if (found) {
                    return lang.value === "zh" ? found.zh : found.en;
                }           // 双语名
                return id;                                                                // 兜底
            };
            const speechCode = function (id) {                                          // 语音合成语言码
                const found = languages.value.find(function (l) {
                    return l.id === id;
                });
                return found ? found.speech : "en-US";
            };
            const methodLabel = function (m) {                                          // 方法文案
                if (m === "phrase") {
                    return t("phraseMethod");
                }
                if (m === "dictionary") {
                    return t("dictMethod");
                }
                if (m === "identity") {
                    return t("method");
                }
                return t("mixedMethod");
            };

            // ---------------- 认证
            async function submitAuth() {
                authBusy.value = true;
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";
                    const body = authMode.value === "login"
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };
                    const data = await UI.post(path, body);
                    UI.setToken(data.token);
                    await afterLogin(data.user);
                    UI.toast(t("welcomeBack"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                } finally {
                    authBusy.value = false;
                }
            }

            async function afterLogin(userData) {
                user.value = userData;                                                    // 保存用户
                page.value = "translate";                                                 // 回翻译台
                await Promise.all([loadLanguages(), loadPhrases()]);                       // 加载基础数据
            }

            async function logout() {
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");
                user.value = null;
                result.value = null;
                bubbles.value = [];
                page.value = "translate";
            }

            function handleUnauthorized() {
                user.value = null;
                UI.toast("Session expired", "warn");
            }

            function toggleLang() {
                lang.value = lang.value === "en" ? "zh" : "en";
                UI.setLang(lang.value);
                document.documentElement.setAttribute("lang", lang.value);
            }

            function toggleTheme() {
                theme.value = theme.value === "dark" ? "light" : "dark";
                UI.setTheme(theme.value);
            }

            function go(targetPage) {
                page.value = targetPage;
                if (targetPage === "history") {
                    loadHistory();
                }
                if (targetPage === "users") {
                    loadUsers();
                }
                if (targetPage === "audit") {
                    loadAudit();
                }
                if (targetPage === "stats") {
                    loadStats();
                }
                if (targetPage === "phrasebook" && !phrases.value.length) {
                    loadPhrases();
                }
                window.scrollTo({top: 0, behavior: "smooth"});
            }

            function initials(name) {
                return UI.initials(name);
            }

            // ---------------- 数据
            async function loadLanguages() {
                try {
                    const data = await UI.get("/api/engine/languages");                     // 请求
                    languages.value = data.languages;                                       // 语言
                    categories.value = data.categories;                                     // 分类
                    phraseTotal.value = data.phrase_count;                                  // 短语数
                    dictTotal.value = data.dict_count;                                      // 词典数
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadPhrases() {
                try {
                    const data = await UI.get("/api/engine/phrases");                       // 请求
                    phrases.value = data.items;                                             // 短语
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            const filteredPhrases = computed(function () {                              // 短语本过滤
                const q = phraseQuery.value.trim().toLowerCase();                         // 关键词
                return phrases.value.filter(function (p) {
                    if (phraseCat.value && p.cat !== phraseCat.value) {
                        return false;
                    }      // 分类过滤
                    if (!q) {
                        return true;
                    }                                                // 无关键词
                    return (p.zh + p.en + p.ja + p.ko).toLowerCase().indexOf(q) >= 0;        // 四语搜索
                });
            });

            // ---------------- 翻译
            function swapLangs() {                                                      // 互换语言
                const a = source.value === "auto" ? "zh" : source.value;                   // 自动识别时以中文为基准
                source.value = target.value;                                              // 目标变源
                target.value = a;                                                         // 源变目标
                UI.toast(t("swapDone"), "ok");                                            // 提示
            }

            async function runTranslate(payload, keepResult) {                           // 统一翻译请求
                busy.value = true;                                                        // 忙碌
                try {
                    const data = await UI.post("/api/engine/translate", payload);            // 请求
                    if (keepResult !== false) {
                        result.value = data;
                    }                      // 单句模式保存结果
                    return data;                                                            // 返回
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                    return null;                                                            // 失败
                } finally {
                    busy.value = false;                                                     // 解除忙碌
                }
            }

            async function translate() {                                                // 单句翻译
                if (!text.value.trim()) {
                    UI.toast(t("emptyInput"), "warn");
                    return;
                }     // 空输入
                const data = await runTranslate({
                    text: text.value,
                    source: source.value,
                    target: target.value,
                    mode: "single"
                });  // 请求
                if (data && source.value === "auto") {
                    source.value = data.source_lang;
                }  // 自动识别后固定源语言
            }

            async function sendDialog(side) {                                            // 对话发送
                const isMe = side === "me";                                                // 是否我方
                const value = isMe ? text.value : partnerText.value;                       // 取文本
                if (!value.trim()) {
                    UI.toast(t("emptyInput"), "warn");
                    return;
                }          // 空输入
                const payload = isMe
                    ? {
                        text: value,
                        source: source.value === "auto" ? "auto" : source.value,
                        target: target.value,
                        mode: "dialog"
                    }
                    : {
                        text: value,
                        source: target.value,
                        target: source.value === "auto" ? "zh" : source.value,
                        mode: "dialog"
                    };  // 方向
                const data = await runTranslate(payload, false);                           // 请求
                if (!data) {
                    return;
                }                                                     // 失败
                bubbles.value.push({
                    side: side,                                                              // 归属
                    text: value,                                                             // 原文
                    translated: data.translation,                                            // 译文
                    from: data.source_lang, to: data.target_lang,                            // 方向
                    method: data.method, confidence: data.confidence,                        // 方法
                    at: new Date().toLocaleTimeString(),                                     // 时间
                });
                if (isMe) {
                    text.value = "";
                } else {
                    partnerText.value = "";
                }             // 清输入
                nextTick(function () {
                    window.scrollTo({top: document.body.scrollHeight, behavior: "smooth"});
                });  // 滚到底
            }

            function resetChat() {
                bubbles.value = [];
            }                                 // 清空对话
            function clearAll() {
                text.value = "";
                result.value = null;
            }                 // 清空输入与结果
            function copyResult() {                                                      // 复制译文
                if (!result.value) {
                    return;
                }                                             // 无结果
                UI.copy(result.value.translation).then(function () {
                    UI.toast(t("copyDone"), "ok");
                });  // 复制
            }

            function copyBubble(b) {
                UI.copy(b.translated).then(function () {
                    UI.toast(t("copyDone"), "ok");
                });
            }  // 复制气泡译文

            // ---------------- 语音
            function speak(txt, langId) {                                                // 朗读
                if (!txt) {
                    return;
                }                                                      // 空文本
                if (!("speechSynthesis" in window)) {
                    UI.toast(t("speakUnavailable"), "warn");
                    return;
                }  // 不支持
                try {
                    window.speechSynthesis.cancel();                                         // 停止上一段
                    const utter = new SpeechSynthesisUtterance(txt);                          // 构造语音
                    utter.lang = speechCode(langId);                                          // 语言
                    utter.rate = 0.95;                                                        // 语速
                    window.speechSynthesis.speak(utter);                                      // 朗读
                } catch (e) {
                    UI.toast(t("speakUnavailable"), "warn");
                }                    // 失败提示
            }

            function startListen() {                                                     // 语音输入
                const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;  // 兼容命名
                if (!Recognition) {
                    UI.toast(t("micUnavailable"), "warn");
                    return;
                }         // 不支持
                const rec = new Recognition();                                             // 实例
                rec.lang = speechCode(source.value === "auto" ? "zh" : source.value);       // 识别语言
                rec.interimResults = false;                                                // 只取最终结果
                rec.maxAlternatives = 1;                                                   // 一个候选
                listening.value = true;                                                    // 界面状态
                rec.onresult = function (event) {                                          // 识别成功
                    const said = event.results[0][0].transcript;                             // 文本
                    text.value = said;                                                       // 填进输入框
                    UI.toast(said, "ok");                                                    // 提示听到了什么
                };
                rec.onerror = function () {
                    UI.toast(t("micUnavailable"), "warn");
                    listening.value = false;
                };  // 失败
                rec.onend = function () {
                    listening.value = false;
                };                       // 结束
                try {
                    rec.start();
                } catch (e) {
                    listening.value = false;
                    UI.toast(t("micUnavailable"), "warn");
                }  // 启动
            }

            function speakResult() {                                                     // 朗读译文
                if (!result.value) {
                    return;
                }                                             // 无结果
                speak(result.value.translation, result.value.target_lang);                 // 按目标语言朗读
            }

            // ---------------- 短语本
            function usePhrase(p) {                                                      // 使用某条短语
                source.value = "zh";                                                       // 中文作为源
                text.value = p.zh;                                                         // 填入中文
                mode.value = "single";                                                     // 单句模式
                page.value = "translate";                                                  // 回翻译台
                translate();                                                               // 立即翻译
            }

            function phraseCats() {
                return categories.value;
            }                           // 分类列表（模板用）

            // ---------------- 对齐热力图
            function alignmentHeat() {                                                   // 生成热力图 SVG
                if (!result.value || !result.value.alignment || !result.value.alignment.weights.length) {
                    return "";
                }  // 无数据
                const matrix = result.value.alignment.weights.map(function (row) {
                    return row.map(function (v) {
                        return Math.round(v * 100);
                    });            // 转成 0~100 的整数便于显示
                });
                return UI.heatmap(matrix, {labels: result.value.alignment.rows, cell: 46});  // 画图
            }

            // ---------------- 历史
            async function loadHistory() {
                try {
                    const data = await UI.get("/api/engine/history");
                    history.value = data.items || [];
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteHistory(item) {
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");
                if (!ok) {
                    return;
                }
                try {
                    await UI.del("/api/records/" + item.id);
                    history.value = history.value.filter(function (h) {
                        return h.id !== item.id;
                    });
                    UI.toast(t("deleted"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function reuseHistory(item) {                                               // 载入历史
                text.value = item.text || "";                                             // 原文
                source.value = item.source || "auto";                                     // 源语言
                target.value = item.target || "en";                                       // 目标语言
                mode.value = "single";                                                    // 单句模式
                page.value = "translate";                                                 // 回翻译台
                translate();                                                              // 重新翻译
            }

            // ---------------- 设置
            async function updatePassword() {
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);
                    UI.setToken(data.token);
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";
                    UI.toast(t("passwordUpdated"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function submitFeedback() {
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});
                    feedback.comment = "";
                    UI.toast(t("feedbackThanks"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            // ---------------- 管理端
            async function loadUsers() {
                try {
                    const data = await UI.get("/api/admin/users");
                    users.value = data.users;
                    userStats.value = data.stats;
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function createUser() {
                const payload = {username: "", password: "", display_name: "", role: "user"};
                const id = await UI.modal({
                    title: t("createUser"),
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
                }
                try {
                    await UI.post("/api/admin/users", payload);
                    UI.toast(t("userCreated"), "ok");
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function toggleActive(u) {
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function resetUserPassword(u) {
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");
                if (!value) {
                    return;
                }
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});
                    UI.toast(t("saved"), "ok");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function deleteUser(u) {
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));
                if (!ok) {
                    return;
                }
                try {
                    await UI.del("/api/admin/users/" + u.id);
                    await loadUsers();
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadAudit() {
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function exportAudit() {
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});
                    const blob = await resp.blob();
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();
                    URL.revokeObjectURL(url);
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function loadStats() {
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function actionBars() {
                if (!stats.value) {
                    return "";
                }
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });
                return UI.barChart(items, {width: 640, height: 230});
            }

            // ---------------- 初始化
            onMounted(async function () {
                UI.onUnauthorized = handleUnauthorized;
                UI.setTheme(theme.value);
                document.documentElement.setAttribute("lang", lang.value);
                try {
                    const m = await UI.get("/api/meta");
                    meta.value = m;
                    document.title = localText(m.name_en, m.name_zh);
                    document.documentElement.style.setProperty("--accent", m.accent || "#3b82f6");
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f43f5e");
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));
                } catch (e) { /* 不阻塞 */
                }
                if (UI.getToken()) {
                    try {
                        const me = await UI.get("/api/auth/me");
                        await afterLogin(me.user);
                    } catch (e) {
                        UI.setToken("");
                    }
                }
            });

            function hexToSoft(hex) {
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
                if (!m) {
                    return "rgba(59,130,246,0.14)";
                }
                const n = parseInt(m[1], 16);
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
                return "rgba(" + r + "," + g + "," + b + ",0.14)";
            }

            // ---------------- 暴露给模板
            return {
                UI, t, localText, lang, theme, meta, user, page, authMode, authForm, authBusy,
                languages, categories, source, target, text, result, busy, mode, bubbles, partnerText, listening,
                phraseTotal, dictTotal, phrases, phraseCat, phraseQuery, filteredPhrases,
                history, users, userStats, audit, stats, pwdForm, feedback,
                navGroups, pageTitle, isAdmin, langName, methodLabel, phraseCats,
                toggleLang, toggleTheme, go, initials, submitAuth, logout, loadLanguages, loadPhrases,
                swapLangs, translate, sendDialog, resetChat, clearAll, copyResult, copyBubble,
                speak, startListen, speakResult, usePhrase, alignmentHeat,
                loadHistory, deleteHistory, reuseHistory, updatePassword, submitFeedback,
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,
                loadAudit, exportAudit, loadStats, actionBars,
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">TR</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 12</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('phraseCount') }} {{ phraseTotal }} · {{ t('dictCount') }} {{ dictTotal }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('sub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('alignmentHint') }}</span></div></div>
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
      <div class="brand-mark">TR</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 12 · 4 languages</div>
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
      <!-- ================= 翻译台 ================= -->
      <section v-if="page === 'translate'" class="fade-in">
        <div class="page-head"><h2>{{ t('title') }}</h2><p>{{ t('sub') }}</p></div>

        <div class="card mb-16">
          <div class="lang-bar">
            <div class="field" style="margin:0;flex:1;min-width:150px">
              <label class="label">{{ t('from') }}</label>
              <select class="select" v-model="source">
                <option value="auto">{{ t('auto') }}</option>
                <option v-for="l in languages" :key="l.id" :value="l.id">{{ localText(l.en, l.zh) }} · {{ l.native }}</option>
              </select>
            </div>
            <button class="btn ghost swap" @click="swapLangs" :title="t('swap')">⇄</button>
            <div class="field" style="margin:0;flex:1;min-width:150px">
              <label class="label">{{ t('to') }}</label>
              <select class="select" v-model="target">
                <option v-for="l in languages" :key="l.id" :value="l.id">{{ localText(l.en, l.zh) }} · {{ l.native }}</option>
              </select>
            </div>
            <div class="seg" style="align-self:flex-end">
              <button :class="{ on: mode === 'single' }" @click="mode = 'single'">{{ t('single') }}</button>
              <button :class="{ on: mode === 'dialog' }" @click="mode = 'dialog'">{{ t('dialog') }}</button>
            </div>
          </div>
        </div>

        <!-- ---------- 单句模式 ---------- -->
        <div class="grid side" v-if="mode === 'single'">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('from') }} · {{ source === 'auto' ? t('auto') : langName(source) }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="startListen" :disabled="listening">{{ listening ? t('speaking') : t('listen') }}</button>
            </div>
            <textarea class="textarea big" v-model="text" :placeholder="t('inputPlaceholder')" @keydown.enter.exact.prevent="translate"></textarea>
            <div class="row wrap mt-12">
              <button class="btn primary" @click="translate" :disabled="busy">{{ busy ? t('translating') : t('translate') }}</button>
              <button class="btn ghost" @click="clearAll">{{ t('clear') }}</button>
              <span class="faint small">{{ text.length }} / 2000</span>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('phraseHit') }}</div>
            <div class="small muted">{{ t('phraseSub') }}</div>
            <button class="btn sm mt-12" @click="go('phrasebook')">{{ t('navPhrasebook') }} →</button>
          </div>

          <div class="card">
            <div class="empty" v-if="!result">
              <div class="big">⇄</div>
              <div class="bold">{{ t('result') }}</div>
              <div class="small">{{ t('alignmentHint') }}</div>
            </div>
            <div v-else class="fade-in">
              <div class="result-head">
                <div class="dir">{{ langName(result.source_lang) }} → {{ langName(result.target_lang) }}</div>
                <div class="result-text">{{ result.translation }}</div>
                <div class="tag-list">
                  <span class="chip" :class="result.confidence >= 0.9 ? 'ok' : (result.confidence >= 0.6 ? 'warn' : 'danger')">{{ t('confidence') }} {{ (result.confidence * 100).toFixed(0) }}%</span>
                  <span class="chip accent">{{ methodLabel(result.method) }}</span>
                  <span class="chip" v-if="result.phrase_ids.length">{{ result.phrase_ids.join(', ') }}</span>
                </div>
                <div class="row mt-12">
                  <button class="btn sm" @click="speakResult">{{ t('speakOut') }}</button>
                  <button class="btn sm ghost" @click="copyResult">{{ t('copy') }}</button>
                </div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('detected') }}</div>
              <div class="prob" v-for="(code, id) in result.probabilities" :key="id">
                <span class="pname">{{ langName(id) }}</span>
                <div class="bar"><i :style="{ width: Math.min(100, code * 100) + '%' }"></i></div>
                <span class="mono tiny">{{ (code * 100).toFixed(1) }}%</span>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('sentences') }}</div>
              <div class="sent" v-for="(s, i) in result.sentences" :key="i">
                <div class="src">{{ s.src }}</div>
                <div class="dst">{{ s.dst }}</div>
                <div class="tiny faint">{{ methodLabel(s.method) }} · {{ (s.confidence * 100).toFixed(0) }}%<span v-if="s.phrase_id"> · {{ s.phrase_id }}</span></div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('alignment') }}</div>
              <div class="tiny faint mb-8">{{ t('alignmentHint') }}</div>
              <div class="align-wrap" v-html="alignmentHeat()"></div>
              <div class="tiny faint mt-8">{{ t('sourceTokens') }}: <span class="mono">{{ result.alignment.rows.join(' · ') }}</span></div>
              <div class="tiny faint">{{ t('targetTokens') }}: <span class="mono">{{ result.alignment.cols.join(' · ') }}</span></div>
              <div class="divider" v-if="result.unknown.length"></div>
              <div class="card-title mb-8" v-if="result.unknown.length">{{ t('unknownWords') }}</div>
              <div class="tag-list">
                <span class="chip warn" v-for="(u, i) in result.unknown" :key="i">{{ u }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- ---------- 对话模式 ---------- -->
        <div class="card" v-else>
          <div class="card-head">
            <div class="card-title">{{ t('dialog') }} · {{ langName(source === 'auto' ? 'zh' : source) }} ⇄ {{ langName(target) }}</div>
            <div class="spacer"></div>
            <span class="chip">{{ bubbles.length }} {{ t('turnCount') }}</span>
            <button class="btn sm ghost" @click="resetChat">{{ t('resetChat') }}</button>
          </div>
          <div class="tiny faint mb-8">{{ t('dialogHint') }}</div>
          <div class="chat">
            <div class="empty" v-if="!bubbles.length">
              <div class="big">💬</div>
              <div class="small">{{ t('dialogHint') }}</div>
            </div>
            <div class="msg" v-for="(b, i) in bubbles" :key="i" :class="b.side">
              <div class="avatar">{{ b.side === 'me' ? '你' : '对' }}</div>
              <div class="bubble">
                <div class="origin">{{ b.text }}</div>
                <div class="trans">{{ b.translated }}</div>
                <div class="tiny faint mt-8">{{ langName(b.from) }} → {{ langName(b.to) }} · {{ methodLabel(b.method) }} · {{ (b.confidence * 100).toFixed(0) }}%</div>
                <div class="row mt-8">
                  <button class="btn sm ghost" @click="speak(b.translated, b.to)">{{ t('speakOut') }}</button>
                  <button class="btn sm ghost" @click="copyBubble(b)">{{ t('copy') }}</button>
                </div>
              </div>
            </div>
          </div>
          <div class="composer">
            <textarea class="textarea" v-model="text" :placeholder="t('inputPlaceholder')" @keydown.enter.exact.prevent="sendDialog('me')"></textarea>
            <button class="btn primary" @click="sendDialog('me')" :disabled="busy">{{ t('send') }}</button>
          </div>
          <div class="composer">
            <textarea class="textarea" v-model="partnerText" :placeholder="t('partnerPlaceholder')" @keydown.enter.exact.prevent="sendDialog('them')"></textarea>
            <button class="btn" @click="sendDialog('them')" :disabled="busy">{{ t('send') }}</button>
          </div>
        </div>
      </section>

      <!-- ================= 短语本 ================= -->
      <section v-if="page === 'phrasebook'" class="fade-in">
        <div class="page-head"><h2>{{ t('phraseTitle') }}</h2><p>{{ t('phraseSub') }}</p></div>
        <div class="card mb-16">
          <div class="row wrap">
            <div class="seg">
              <button :class="{ on: phraseCat === '' }" @click="phraseCat = ''">{{ t('allCats') }}</button>
              <button v-for="c in categories" :key="c.id" :class="{ on: phraseCat === c.id }" @click="phraseCat = c.id">{{ localText(c.en, c.zh) }}</button>
            </div>
            <div class="spacer" style="flex:1"></div>
            <input class="input" style="max-width:260px" v-model="phraseQuery" :placeholder="t('search')" />
          </div>
        </div>
        <div class="phrase-grid">
          <div class="phrase-card" v-for="p in filteredPhrases" :key="p.id">
            <div class="between">
              <span class="chip accent">{{ localText(p.cat_en, p.cat_zh) }}</span>
              <button class="btn sm ghost" @click="usePhrase(p)">{{ t('use') }}</button>
            </div>
            <div class="p-zh">{{ p.zh }}</div>
            <div class="p-en">{{ p.en }}</div>
            <div class="p-small">{{ p.ja }}</div>
            <div class="p-small">{{ p.ko }}</div>
            <div class="tiny faint mt-8">{{ p.id }}</div>
          </div>
        </div>
        <div class="card" v-if="!filteredPhrases.length">
          <div class="empty"><div class="big">❝</div><div class="small">{{ t('noPhrases') }}</div></div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card" v-if="!history.length">
          <div class="empty"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
        </div>
        <div class="col" v-else>
          <div class="card hist" v-for="h in history" :key="h.id">
            <div class="between">
              <div class="small faint">{{ UI.fmtDate(h.at) }} · {{ langName(h.source) }} → {{ langName(h.target) }} · {{ methodLabel(h.method) }} · {{ ((h.confidence || 0) * 100).toFixed(0) }}%</div>
              <div class="row">
                <button class="btn sm" @click="reuseHistory(h)">{{ t('use') }}</button>
                <button class="btn sm ghost" @click="deleteHistory(h)">{{ t('delete') }}</button>
              </div>
            </div>
            <div class="mt-8">{{ h.text }}</div>
            <div class="bold mt-8">{{ h.translation }}</div>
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
    });

    app.mount("#app");                                                             // 挂载
})();                                                                             // IIFE 结束
