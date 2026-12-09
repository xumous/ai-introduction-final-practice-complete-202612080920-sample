// app.js —— 项目 18「农业病虫害识别与防治专家」前端单页应用（Vue 3 全局构建，零打包）。
//
// 页面结构：
// 1. 登录 / 注册；
// 2. 诊断页：上传图片或选择内置样本 → canvas 提取 20 维特征 → 诊断卡 / 置信条 / PCA 散点 / 三段式防治；
// 3. 病害知识库、历史、设置；
// 4. 管理端：用户、审计、统计、知识库编辑。
//
// 为什么把特征提取放在前端：图像只在用户浏览器里处理，不上传原图，隐私更好；
// 后端只接收 20 个数字，带宽小、可解释性强。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 解构 Vue 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navDiagnose: "Diagnose",
            navLibrary: "Disease library",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            navKb: "Knowledge base",
            diagTitle: "Leaf diagnosis",
            diagSub: "Upload a leaf photo or load a built-in sample. The browser extracts 20 colour and texture features, then SVM + KNN vote.",
            upload: "Upload an image",
            orSample: "or pick a built-in sample",
            clear: "Clear",
            noImage: "No image yet",
            noImageHint: "The preview appears here. Features are extracted locally in your browser.",
            extracted: "20 features extracted",
            feature: "Feature",
            value: "Value",
            runDiagnose: "Diagnose",
            diagnosing: "Diagnosing…",
            chooseFirst: "Upload an image or pick a sample first",
            result: "Diagnosis",
            confidence: "Confidence",
            severity: "Severity",
            top3: "Top-3 candidates",
            svm: "SVM decision",
            knn: "KNN votes",
            signals: "What the model noticed",
            pcaTitle: "PCA of the training set",
            pcaSub: "200 samples projected on the first two principal components; the large dot is your leaf.",
            explained: "Explained variance",
            trainingPoints: "training samples",
            yourLeaf: "your leaf",
            knowledge: "Pathogen & symptoms",
            pathogen: "Pathogen",
            symptoms: "Symptoms",
            cause: "Cause",
            loss: "Expected loss",
            planTitle: "Treatment plan",
            immediate: "Act now",
            plan7: "Next 7 days",
            prevention: "Prevention",
            organic: "Biological control first",
            export: "Export result (JSON)",
            newScan: "New scan",
            libraryTitle: "Disease library",
            librarySub: "Five classes with symptoms, causes and a three-stage, biology-first treatment plan.",
            useSample: "Use as sample",
            edited: "Edited by admin",
            original: "Built-in",
            historyTitle: "Diagnosis history",
            historySub: "Every diagnosis you run while signed in is stored locally.",
            noHistory: "No diagnoses yet.",
            view: "View",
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
            saved: "Saved",
            createdAt: "Created",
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
            kbTitle: "Knowledge base",
            kbSub: "Edit the three treatment stages. Changes are stored in the local database and take effect immediately.",
            edit: "Edit",
            immediateEn: "Act now (English)",
            immediateZh: "Act now (Chinese)",
            plan7En: "Next 7 days (English)",
            plan7Zh: "Next 7 days (Chinese)",
            preventionEn: "Prevention (English)",
            preventionZh: "Prevention (Chinese)",
            onePerLine: "One step per line",
            save: "Save",
            cancel: "Cancel",
            kbSaved: "Knowledge base updated",
            signIn: "Sign in",
            signUp: "Register",
            welcomeBack: "Welcome back",
            createAccount: "Create an account",
            authTitle: "Look at the leaf, not the whole field.",
            authSub: "Colour and texture become 20 numbers; a one-vs-rest SVM and a KNN vote reach a diagnosis and a biology-first cure.",
            authPoint1: "20-dimensional colour + texture features",
            authPoint2: "SVM + KNN with Top-3 confidence",
            authPoint3: "Three-stage plans that start with biocontrol",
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
            welcomeUser: "Signed in as",
            methodTitle: "AI methods used",
            about: "About this build",
            guestNote: "Sign in to save your diagnosis history",
            noSamples: "Loading samples…",
            none: "None",
            moderate: "Moderate",
            high: "High",
            sampleNote: "Built-in sample features (20 dims)",
            imageNote: "Features extracted from your image",
            downloadDone: "Result exported",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navDiagnose: "叶片诊断",
            navLibrary: "病害知识库",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            navKb: "知识库维护",
            diagTitle: "叶片诊断",
            diagSub: "上传叶片照片或选择内置样本；浏览器提取 20 维颜色与纹理特征，再由 SVM + KNN 投票。",
            upload: "上传图片",
            orSample: "或选择内置样本",
            clear: "清空",
            noImage: "还没有图像",
            noImageHint: "预览会显示在这里，特征在浏览器本地提取。",
            extracted: "已提取 20 维特征",
            feature: "特征",
            value: "数值",
            runDiagnose: "开始诊断",
            diagnosing: "诊断中…",
            chooseFirst: "请先上传图片或选择样本",
            result: "诊断结果",
            confidence: "置信度",
            severity: "严重程度",
            top3: "Top-3 候选",
            svm: "SVM 决策值",
            knn: "KNN 投票",
            signals: "模型关注的特征",
            pcaTitle: "训练集 PCA",
            pcaSub: "200 个样本投影到前两个主成分，大点代表你的叶片。",
            explained: "解释方差",
            trainingPoints: "训练样本",
            yourLeaf: "你的叶片",
            knowledge: "病原与症状",
            pathogen: "病原",
            symptoms: "症状",
            cause: "成因",
            loss: "预计损失",
            planTitle: "防治方案",
            immediate: "立即处理",
            plan7: "7 天计划",
            prevention: "预防",
            organic: "优先生物防治",
            export: "导出结果（JSON）",
            newScan: "重新扫描",
            libraryTitle: "病害知识库",
            librarySub: "5 类叶片，包含症状、成因与三段式、生物防治优先的处理方案。",
            useSample: "用作样本",
            edited: "管理员已修改",
            original: "内置",
            historyTitle: "诊断历史",
            historySub: "登录状态下每次诊断都会保存在本地数据库。",
            noHistory: "暂无诊断记录。",
            view: "查看",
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
            saved: "已保存",
            createdAt: "创建于",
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
            kbTitle: "知识库维护",
            kbSub: "编辑三段式防治方案，修改写入本地数据库并立即生效。",
            edit: "编辑",
            immediateEn: "立即处理（英文）",
            immediateZh: "立即处理（中文）",
            plan7En: "7 天计划（英文）",
            plan7Zh: "7 天计划（中文）",
            preventionEn: "预防（英文）",
            preventionZh: "预防（中文）",
            onePerLine: "每行一条步骤",
            save: "保存",
            cancel: "取消",
            kbSaved: "知识库已更新",
            signIn: "登录",
            signUp: "注册",
            welcomeBack: "欢迎回来",
            createAccount: "创建账号",
            authTitle: "看叶片，而不是看整片田。",
            authSub: "颜色与纹理变成 20 个数字；一对多 SVM 与 KNN 投票给出诊断，以及生物防治优先的方案。",
            authPoint1: "20 维颜色 + 纹理特征",
            authPoint2: "SVM + KNN，给出 Top-3 置信度",
            authPoint3: "三段式方案，优先生物防治",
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
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            guestNote: "登录后可保存诊断历史",
            noSamples: "样本加载中…",
            none: "无",
            moderate: "中等",
            high: "高",
            sampleNote: "内置样本特征（20 维）",
            imageNote: "从你的图片提取的特征",
            downloadDone: "结果已导出",
        },
    };                                                                             // 字典结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Crop Doctor",
                name_zh: "农业病虫害识别与防治专家",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17848,
                version: "1.0.0",
                accent: "#65a30d",
                accent2: "#f59e0b"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                         // 语言（默认英文）
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("diagnose");                                               // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证请求中

            // ---------------- 诊断状态
            const canvasEl = ref(null);                                                 // 预览 canvas 元素
            const featureDefs = ref([]);                                                // 20 维特征定义
            const prototypes = ref([]);                                                 // 5 类原型
            const pcaTrain = ref([]);                                                   // 训练集 PCA 点
            const features = ref(null);                                                 // 当前 20 维特征
            const selectedExample = ref("");                                            // 选中的样本 id
            const featureSource = ref("");                                              // sample / image
            const busy = ref(false);                                                    // 诊断中
            const result = ref(null);                                                   // 诊断结果
            const diseases = ref([]);                                                   // 知识库

            // ---------------- 历史 / 管理
            const history = ref([]);                                                    // 历史记录
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单
            const kbEdit = reactive({
                id: "", en: "", zh: "", immediate_en: "", immediate_zh: "",
                plan7_en: "", plan7_zh: "", prevention_en: "", prevention_zh: ""
            });  // 知识库编辑表单

            // ---------------- 翻译与计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 二选一文本
                return lang.value === "zh" ? zh : en;                                     // 按语言返回
            };
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    diagnose: "diagTitle",
                    library: "libraryTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats",
                    kb: "kbTitle"
                };  // 映射
                return t(map[page.value] || "diagTitle");                                 // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航
                const groups = [{
                    label: t("navDiagnose"), items: [
                        {id: "diagnose", icon: "◉", key: "navDiagnose"},                       // 诊断
                        {id: "library", icon: "❧", key: "navLibrary"},                         // 知识库
                        {id: "history", icon: "◷", key: "navHistory"},                         // 历史
                    ]
                }];                                                                     // 第一组
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},                           // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                           // 审计
                            {id: "stats", icon: "◕", key: "navStats"},                           // 统计
                            {id: "kb", icon: "✎", key: "navKb"},                                 // 知识库维护
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                            // 返回
            });
            const selectedProto = computed(function () {                                // 当前样本原型
                return prototypes.value.find(function (p) {
                    return p.id === selectedExample.value;
                }) || null;  // 查找
            });
            const pcaPoints = computed(function () {                                    // PCA 散点
                const colors = {};                                                        // id -> 颜色
                prototypes.value.forEach(function (p) {
                    colors[p.id] = p.color;
                });        // 建映射
                const pts = pcaTrain.value.map(function (p) {                             // 训练点
                    return {x: p.x, y: p.y, r: 2.4, color: colors[p.id] || "var(--muted)", label: p.id};  // 小点
                });
                if (result.value) {                                                       // 查询点
                    pts.push({
                        x: result.value.pca.query.x,
                        y: result.value.pca.query.y,
                        r: 7,
                        color: "#ffffff",
                        label: t("yourLeaf")
                    });  // 大点
                }
                return pts;                                                              // 返回
            });
            const featurePreview = computed(function () {                               // 预览 8 个特征
                if (!features.value) {
                    return [];
                }                                       // 无特征
                return featureDefs.value.slice(0, 8).map(function (f, i) {                // 前 8 个
                    return {key: f.key, en: f.en, zh: f.zh, value: features.value[i]};     // 名称与数值
                });
            });
            const severityClass = function (sev) {                                      // 严重程度颜色
                if (sev === "high") {
                    return "danger";
                }                                  // 高
                if (sev === "moderate") {
                    return "warn";
                }                                // 中
                return "ok";                                                              // 无
            };

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                            // 取反
                UI.setLang(lang.value);                                                   // 记住
                document.documentElement.setAttribute("lang", lang.value);                 // 更新 html lang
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
                if (target === "library" || target === "kb") {
                    loadDiseases();
                }           // 知识库
                window.scrollTo({top: 0, behavior: "smooth"});                           // 回到顶部
            }

            function initials(name) {
                return UI.initials(name);
            }                        // 头像首字母
            function hexToSoft(hex) {                                                   // 16 进制转淡色底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(101,163,13,0.14)";
                }                               // 默认绿
                const n = parseInt(m[1], 16);                                             // 转数字
                return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + ",0.14)";  // 组装
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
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
                    const data = await UI.post(path, body);                                  // 请求
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    authBusy.value = false;                                                 // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "diagnose";                                                  // 回诊断页
                await Promise.all([loadPrototypes(), loadDiseases()]);                    // 并行加载样本与知识库
            }

            async function logout() {                                                   // 退出登录
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                result.value = null;                                                      // 清结果
                page.value = "diagnose";                                                  // 回诊断页
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 样本与知识库
            async function loadPrototypes() {                                           // 拉取特征定义与原型
                try {
                    const data = await UI.get("/api/engine/features");                      // 请求
                    featureDefs.value = data.features || [];                                // 20 维定义
                    prototypes.value = data.prototypes || [];                               // 5 类原型
                    pcaTrain.value = data.pca_points || [];                                 // PCA 训练点
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function loadDiseases() {                                             // 拉取知识库
                try {
                    const data = await UI.get("/api/engine/diseases");                      // 请求
                    diseases.value = data.items || [];                                      // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            function pickExample(proto) {                                               // 选择内置样本
                selectedExample.value = proto.id;                                         // 记录选中
                featureSource.value = "sample";                                          // 来源
                features.value = proto.vector.slice();                                    // 直接使用内置样本特征
                result.value = null;                                                      // 清旧结果
                drawPrototype(proto);                                                     // 画预览
            }

            // ---------------- canvas 预览与特征提取
            function drawPrototype(proto) {                                             // 用原型画一张示意叶片
                const cv = canvasEl.value;                                                // 画布
                if (!cv) {
                    return;
                }                                                      // 还没挂载
                const ctx = cv.getContext("2d");                                          // 2D 上下文
                const v = proto.vector;                                                   // 20 维原型
                const base = "rgb(" + Math.round(v[0] * 255) + "," + Math.round(v[1] * 255) + "," + Math.round(v[2] * 255) + ")";  // 主色
                ctx.clearRect(0, 0, 256, 256);                                            // 清空
                ctx.fillStyle = "#e9f3df";                                                // 浅色底
                ctx.fillRect(0, 0, 256, 256);                                             // 填充底
                ctx.fillStyle = base;                                                     // 叶色
                ctx.beginPath();                                                          // 开始路径
                ctx.ellipse(128, 128, 96, 62, -0.35, 0, Math.PI * 2);                      // 椭圆叶片
                ctx.fill();                                                               // 填充
                ctx.strokeStyle = "rgba(0,0,0,0.16)";                                      // 叶脉颜色
                ctx.lineWidth = 3;                                                        // 叶脉宽度
                ctx.beginPath();
                ctx.moveTo(48, 168);
                ctx.lineTo(208, 88);
                ctx.stroke();   // 主叶脉
                const spots = Math.round(v[19] * 140);                                     // 病斑数量
                const rnd = (function (seed) {                                            // 简易可复现随机
                    let s = seed;                                                           // 种子
                    return function () {
                        s = (s * 9301 + 49297) % 233280;
                        return s / 233280;
                    };  // 线性同余
                })(proto.id.length * 97 + spots);                                         // 用 id 长度做种子
                for (let i = 0; i < spots; i++) {                                         // 逐个病斑
                    const x = 40 + rnd() * 176;                                             // 横坐标
                    const y = 70 + rnd() * 120;                                             // 纵坐标
                    const r = 2 + rnd() * 5;                                                // 半径
                    if (proto.id === "powdery_mildew") {
                        ctx.fillStyle = "rgba(255,255,255,0.9)";
                    }        // 白粉
                    else if (proto.id === "rust") {
                        ctx.fillStyle = "rgba(194,84,20,0.85)";
                    }              // 锈斑
                    else if (proto.id === "rice_blast") {
                        ctx.fillStyle = "rgba(226,228,220,0.85)";
                    }      // 灰白梭形斑
                    else if (proto.id === "leaf_spot") {
                        ctx.fillStyle = "rgba(84,56,24,0.8)";
                    }           // 褐斑
                    else {
                        ctx.fillStyle = "rgba(255,255,255,0.25)";
                    }                                    // 健康叶的高光
                    ctx.beginPath();                                                        // 开始路径
                    ctx.ellipse(x, y, r * 1.4, r, rnd() * 3, 0, Math.PI * 2);                 // 椭圆病斑
                    ctx.fill();                                                             // 填充
                }
            }

            function onFile(event) {                                                    // 上传图片
                const file = event.target.files && event.target.files[0];                  // 取第一个文件
                if (!file) {
                    return;
                }                                                    // 没选
                if (!/^image\//.test(file.type)) {                                        // 类型校验
                    UI.toast("Image files only", "warn");                                   // 提示
                    return;                                                                 // 结束
                }
                const url = URL.createObjectURL(file);                                    // 临时地址
                const img = new Image();                                                  // 图片对象
                img.onload = function () {                                                // 加载完成
                    const cv = canvasEl.value;                                              // 画布
                    if (!cv) {
                        URL.revokeObjectURL(url);
                        return;
                    }                          // 没有画布
                    const ctx = cv.getContext("2d", {willReadFrequently: true});           // 上下文
                    const scale = Math.max(256 / img.width, 256 / img.height);               // 等比裁剪的比例
                    const w = img.width * scale, h = img.height * scale;                     // 缩放后尺寸
                    ctx.clearRect(0, 0, 256, 256);                                           // 清空
                    ctx.drawImage(img, (256 - w) / 2, (256 - h) / 2, w, h);                  // 居中绘制
                    URL.revokeObjectURL(url);                                                // 释放地址
                    features.value = extractFeatures(cv);                                    // 提取特征
                    featureSource.value = "image";                                          // 来源
                    selectedExample.value = "";                                             // 取消样本选中
                    result.value = null;                                                    // 清旧结果
                };
                img.src = url;                                                            // 开始加载
            }

            function extractFeatures(cv) {                                              // 从 canvas 提取 20 维特征
                const ctx = cv.getContext("2d", {willReadFrequently: true});             // 上下文
                const W = cv.width, H = cv.height, N = W * H;                             // 尺寸
                const data = ctx.getImageData(0, 0, W, H).data;                            // 像素数据
                let sr = 0, sg = 0, sb = 0, sr2 = 0, sg2 = 0, sb2 = 0;                     // RGB 一阶 / 二阶累加
                let sh = 0, ss = 0, sv = 0;                                               // HSV 累加
                let green = 0, yellow = 0, brown = 0, lesion = 0, exgreen = 0;             // 颜色比例累加
                const gray = new Float32Array(N);                                          // 灰度数组
                for (let i = 0; i < N; i++) {                                             // 遍历像素
                    const r = data[i * 4] / 255, g = data[i * 4 + 1] / 255, b = data[i * 4 + 2] / 255;  // 归一化
                    sr += r;
                    sg += g;
                    sb += b;                                              // 一阶和
                    sr2 += r * r;
                    sg2 += g * g;
                    sb2 += b * b;                               // 二阶和
                    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;       // 最大 / 最小 / 差
                    let h = 0;                                                              // 色相
                    if (d > 1e-6) {                                                         // 非灰度
                        if (mx === r) {
                            h = ((g - b) / d) % 6;
                        }                               // 红区
                        else if (mx === g) {
                            h = (b - r) / d + 2;
                        }                            // 绿区
                        else {
                            h = (r - g) / d + 4;
                        }                                          // 蓝区
                        h *= 60;                                                              // 转角度
                        if (h < 0) {
                            h += 360;
                        }                                              // 归一化到 0~360
                    }
                    sh += h / 360;                                                          // 色相累加
                    ss += mx > 0 ? d / mx : 0;                                               // 饱和度累加
                    sv += mx;                                                               // 明度累加
                    if (g > r * 1.08 && g > b * 1.08) {
                        green++;
                    }                           // 绿色像素
                    if (r > 0.45 && g > 0.4 && b < 0.35 && r > b * 1.3) {
                        yellow++;
                    }        // 黄色像素
                    if (r > 0.25 && r > g * 1.05 && g > b && b < 0.3) {
                        brown++;
                    }           // 褐色像素
                    exgreen += Math.max(0, (2 * g - r - b) / 2);                             // 超绿指数
                    if ((r > 0.2 && r > g * 1.02 && b < 0.35 && mx < 0.7) || (mx > 0.72 && d < 0.12)) {
                        lesion++;
                    }  // 病斑 / 白粉
                    gray[i] = 0.299 * r + 0.587 * g + 0.114 * b;                             // 灰度
                }
                // 边缘：Sobel 近似（只用前后左右差分），统计密度、强度与拉普拉斯能量。
                let edgeCount = 0, edgeSum = 0, lapSum = 0, diffSum = 0;                   // 边缘统计
                let interior = 0;                                                          // 内部像素数
                for (let y = 1; y < H - 1; y++) {                                          // 行
                    for (let x = 1; x < W - 1; x++) {                                        // 列
                        const i = y * W + x;                                                   // 下标
                        const gx = gray[i + 1] - gray[i - 1];                                  // 水平差分
                        const gy = gray[i + W] - gray[i - W];                                  // 垂直差分
                        const mag = Math.sqrt(gx * gx + gy * gy);                              // 梯度幅值
                        edgeSum += mag;                                                        // 强度累加
                        diffSum += Math.abs(gx) + Math.abs(gy);                                // 均匀度用
                        if (mag > 0.08) {
                            edgeCount++;
                        }                                       // 边缘计数
                        lapSum += Math.abs(4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - W] - gray[i + W]);  // 拉普拉斯
                        interior++;                                                            // 内部计数
                    }
                }
                // 灰度熵：64 桶直方图，除以 log2(64) 归一到 0~1。
                const hist = new Array(64).fill(0);                                        // 直方图
                for (let i = 0; i < N; i++) {
                    hist[Math.min(63, Math.floor(gray[i] * 64))]++;
                }  // 统计
                let entropy = 0;                                                           // 熵
                for (let k = 0; k < 64; k++) {                                             // 遍历桶
                    const p = hist[k] / N;                                                   // 概率
                    if (p > 0) {
                        entropy -= p * Math.log(p) / Math.LN2;
                    }                    // -p log2 p
                }
                const meanR = sr / N, meanG = sg / N, meanB = sb / N;                      // RGB 均值
                const sdR = Math.sqrt(Math.max(0, sr2 / N - meanR * meanR));               // 红色标准差
                const sdG = Math.sqrt(Math.max(0, sg2 / N - meanG * meanG));               // 绿色标准差
                const sdB = Math.sqrt(Math.max(0, sb2 / N - meanB * meanB));               // 蓝色标准差
                let grayMean = 0;                                                          // 灰度均值
                for (let i = 0; i < N; i++) {
                    grayMean += gray[i];
                }                       // 累加
                grayMean /= N;                                                             // 求均值
                let grayVar = 0;                                                           // 灰度方差
                for (let i = 0; i < N; i++) {
                    grayVar += (gray[i] - grayMean) * (gray[i] - grayMean);
                }  // 累加
                const contrast = Math.sqrt(grayVar / N);                                   // 对比度 = 灰度标准差
                const clamp01 = function (v) {
                    return Math.max(0, Math.min(1, v));
                };       // 夹取工具
                return [                                                                   // 返回 20 维
                    clamp01(meanR), clamp01(meanG), clamp01(meanB),                          // 0-2 RGB 均值
                    clamp01(sdR / 0.4), clamp01(sdG / 0.4), clamp01(sdB / 0.4),              // 3-5 RGB 标准差
                    clamp01(sh / N), clamp01(ss / N), clamp01(sv / N),                       // 6-8 HSV 均值
                    green / N, yellow / N, brown / N,                                        // 9-11 颜色比例
                    clamp01(exgreen / N * 2),                                                // 12 超绿指数
                    edgeCount / interior,                                                    // 13 边缘密度
                    clamp01(edgeSum / interior),                                             // 14 边缘强度
                    clamp01(lapSum / interior * 3),                                          // 15 拉普拉斯能量
                    clamp01(entropy / 6),                                                    // 16 灰度熵
                    clamp01(contrast * 4),                                                   // 17 对比度
                    clamp01(1 - diffSum / interior * 6),                                     // 18 均匀度
                    lesion / N,                                                              // 19 病斑比例
                ].map(function (v) {
                    return Math.round(v * 10000) / 10000;
                });             // 保留 4 位小数
            }

            // ---------------- 诊断
            async function runDiagnose() {                                              // 提交诊断
                if (!features.value || features.value.length < 20) {                      // 没有特征
                    UI.toast(t("chooseFirst"), "warn");                                     // 提示
                    return;                                                                 // 结束
                }
                busy.value = true;                                                        // 忙碌
                try {
                    result.value = await UI.post("/api/engine/diagnose", {features: features.value});  // 请求
                    UI.toast(t("saved"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    busy.value = false;                                                     // 解除忙碌
                }
            }

            function newScan() {                                                        // 重新扫描
                result.value = null;                                                      // 清结果
                features.value = null;                                                    // 清特征
                selectedExample.value = "";                                               // 清样本
                featureSource.value = "";                                                 // 清来源
                const cv = canvasEl.value;                                                // 画布
                if (cv) {
                    cv.getContext("2d").clearRect(0, 0, cv.width, cv.height);
                }      // 清空预览
            }

            function exportResult() {                                                   // 导出结果
                if (!result.value) {
                    return;
                }                                            // 无结果
                UI.download("crop-diagnosis.json", JSON.stringify(result.value, null, 2), "application/json");  // 下载
                UI.toast(t("downloadDone"), "ok");                                        // 提示
            }

            function useDiseaseAsSample(item) {                                         // 知识库卡片直接诊断
                const proto = prototypes.value.find(function (p) {
                    return p.id === item.id;
                });  // 找原型
                if (!proto) {
                    return;
                }                                                   // 没有
                page.value = "diagnose";                                                  // 切页
                nextTick(function () {
                    pickExample(proto);
                });                            // 等画布挂载后绘制
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    const data = await UI.get("/api/engine/history");                       // 请求
                    history.value = data.items || [];                                       // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function openHistory(item) {                                          // 回看一条历史
                try {
                    const data = await UI.get("/api/engine/history/" + item.id);            // 请求详情
                    result.value = data;                                                    // 展示结果
                    features.value = data.features;                                         // 恢复特征
                    selectedExample.value = "";                                             // 取消样本
                    featureSource.value = "image";                                          // 标记来源
                    page.value = "diagnose";                                                // 切到诊断页
                    nextTick(function () {
                        drawFromVector(data.features);
                    });                // 用特征画一张示意
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            function drawFromVector(vector) {                                           // 用任意特征画示意
                if (!canvasEl.value) {
                    return;
                }                                          // 没有画布
                drawPrototype({id: "history", vector: vector});                         // 复用原型绘制
            }

            async function deleteRecord(item) {                                         // 删除记录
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
            async function updatePassword() {                                           // 改密
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);               // 请求
                    UI.setToken(data.token);                                                // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                    // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function submitFeedback() {                                           // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                  // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                    // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                          // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                 // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function createUser() {                                               // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                               // 弹窗
                    title: t("createUser"),                                                 // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>'
                        + '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>'
                        + '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>'
                        + '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                  // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary", onClick: function (box) {  // 确认
                                payload.username = box.querySelector("#cu-name").value;              // 用户名
                                payload.password = box.querySelector("#cu-pass").value;              // 密码
                                payload.display_name = box.querySelector("#cu-display").value;       // 显示名
                                payload.role = box.querySelector("#cu-role").value;                  // 角色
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
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});       // 请求
                    await loadUsers();                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            async function resetUserPassword(u) {                                       // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");       // 输入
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
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));         // 确认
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

            async function exportAudit() {                                              // 导出审计
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                         // 二进制
                    const url = URL.createObjectURL(blob);                                  // 地址
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();  // 下载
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

            function actionBars() {                                                     // 动作分布
                if (!stats.value) {
                    return "";
                }                                          // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                   // 画图
            }

            function openKbEditor(item) {                                               // 打开知识库编辑弹窗
                kbEdit.id = item.id;
                kbEdit.en = item.en;
                kbEdit.zh = item.zh;            // 基本信息
                kbEdit.immediate_en = item.immediate.map(function (s) {
                    return s.en;
                }).join("\n");  // 立即处理英文
                kbEdit.immediate_zh = item.immediate.map(function (s) {
                    return s.zh;
                }).join("\n");  // 立即处理中文
                kbEdit.plan7_en = item.plan7.map(function (s) {
                    return s.en;
                }).join("\n");          // 7 天英文
                kbEdit.plan7_zh = item.plan7.map(function (s) {
                    return s.zh;
                }).join("\n");          // 7 天中文
                kbEdit.prevention_en = item.prevention.map(function (s) {
                    return s.en;
                }).join("\n");  // 预防英文
                kbEdit.prevention_zh = item.prevention.map(function (s) {
                    return s.zh;
                }).join("\n");  // 预防中文
                const area = function (id, label, value) {                                // 生成一个文本域
                    return '<div class="field"><label class="label">' + label + '</label><textarea class="textarea kb-area" id="' + id + '">' + UI.escape(value) + "</textarea></div>";  // HTML
                };
                UI.modal({                                                               // 弹窗
                    title: t("edit") + " · " + localText(item.en, item.zh),                 // 标题
                    wide: true,                                                            // 宽版
                    html: '<div class="kb-grid">'
                        + area("kb-i-en", t("immediateEn"), kbEdit.immediate_en)
                        + area("kb-i-zh", t("immediateZh"), kbEdit.immediate_zh)
                        + area("kb-p-en", t("plan7En"), kbEdit.plan7_en)
                        + area("kb-p-zh", t("plan7Zh"), kbEdit.plan7_zh)
                        + area("kb-v-en", t("preventionEn"), kbEdit.prevention_en)
                        + area("kb-v-zh", t("preventionZh"), kbEdit.prevention_zh)
                        + '</div>',                                                        // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                  // 取消
                        {
                            id: "ok", label: t("save"), kind: "primary", onClick: function (box) {  // 保存
                                const text = function (id) {
                                    return box.querySelector("#" + id).value.split("\n").filter(function (s) {
                                        return s.trim();
                                    });
                                };  // 按行拆分
                                kbEdit.immediate_en = text("kb-i-en").join("\n");
                                kbEdit.immediate_zh = text("kb-i-zh").join("\n");  // 立即处理
                                kbEdit.plan7_en = text("kb-p-en").join("\n");
                                kbEdit.plan7_zh = text("kb-p-zh").join("\n");          // 7 天
                                kbEdit.prevention_en = text("kb-v-en").join("\n");
                                kbEdit.prevention_zh = text("kb-v-zh").join("\n");  // 预防
                            }
                        },
                    ],
                }).then(function (id) {                                                  // 弹窗关闭后
                    if (id === "ok") {
                        saveKnowledge();
                    }                                   // 保存
                });
            }

            async function saveKnowledge() {                                            // 保存知识库
                const split = function (text) {
                    return String(text || "").split("\n").filter(function (s) {
                        return s.trim();
                    });
                };  // 按行拆分
                const payload = {                                                         // 请求体
                    immediate: {en: split(kbEdit.immediate_en), zh: split(kbEdit.immediate_zh)},  // 立即处理
                    plan7: {en: split(kbEdit.plan7_en), zh: split(kbEdit.plan7_zh)},              // 7 天
                    prevention: {en: split(kbEdit.prevention_en), zh: split(kbEdit.prevention_zh)},  // 预防
                };
                try {
                    const data = await UI.patch("/api/engine/diseases/" + kbEdit.id, payload);  // 请求
                    diseases.value = data.items || [];                                      // 更新
                    UI.toast(t("kbSaved"), "ok");                                           // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                             // 错误
            }

            // ---------------- 初始化
            onMounted(async function () {                                               // 页面挂载
                UI.onUnauthorized = handleUnauthorized;                                   // 注册 401 回调
                UI.setTheme(theme.value);                                                 // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                 // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                    // 元信息
                    meta.value = m;                                                         // 保存
                    document.title = localText(m.name_en, m.name_zh);                       // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#65a30d");  // 主题色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#f59e0b");  // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 元信息失败不阻塞 */
                }
                await Promise.all([loadPrototypes(), loadDiseases()]);                     // 公开数据
                if (UI.getToken()) {                                                      // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                              // 校验会话
                        await afterLogin(me.user);                                            // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                        // 失效则清掉
                }
            });

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                canvasEl, featureDefs, prototypes, pcaTrain, features, selectedExample,    // 诊断
                featureSource, busy, result, diseases,                                     // 诊断
                history, users, userStats, audit, stats, pwdForm, feedback, kbEdit,        // 历史 / 管理
                isAdmin, pageTitle, navGroups, selectedProto, pcaPoints, featurePreview,  // 计算属性
                severityClass, toggleLang, toggleTheme, go, initials, localText,           // 工具
                submitAuth, logout, loadPrototypes, loadDiseases, pickExample, onFile,     // 认证 / 样本
                extractFeatures, runDiagnose, newScan, exportResult, useDiseaseAsSample,   // 诊断
                loadHistory, openHistory, deleteRecord,                                    // 历史
                updatePassword, submitFeedback,                                            // 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,         // 管理
                loadAudit, exportAudit, loadStats, actionBars, openKbEditor, saveKnowledge, // 管理
            };
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">CD</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 18</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('diagSub') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('top3') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('planTitle') }}</span></div></div>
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
      <div class="brand-mark">CD</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 18 · Crop Doctor</div>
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
      <!-- ================= 叶片诊断 ================= -->
      <section v-if="page === 'diagnose'" class="fade-in">
        <div class="page-head"><h2>{{ t('diagTitle') }}</h2><p>{{ t('diagSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('upload') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="newScan">{{ t('clear') }}</button>
            </div>
            <label class="upload-box">
              <input type="file" accept="image/*" @change="onFile" class="file-input" />
              <span class="upload-ico">⇧</span>
              <span class="small">{{ t('upload') }}</span>
              <span class="tiny faint">JPG / PNG · processed locally</span>
            </label>
            <div class="samples mt-12">
              <span class="tiny faint" style="width:100%">{{ t('orSample') }}</span>
              <button class="sample" v-for="p in prototypes" :key="p.id" :class="{ on: selectedExample === p.id }" @click="pickExample(p)">
                <i :style="{ background: p.color }"></i>{{ lang === 'zh' ? p.zh : p.en }}
              </button>
            </div>
            <div class="canvas-wrap mt-12">
              <canvas ref="canvasEl" width="256" height="256" class="preview-canvas"></canvas>
              <div class="canvas-empty" v-if="!features">
                <div class="big">❧</div>
                <div class="bold small">{{ t('noImage') }}</div>
                <div class="tiny faint">{{ t('noImageHint') }}</div>
              </div>
            </div>
            <div class="small faint mt-8" v-if="featureSource">{{ featureSource === 'sample' ? t('sampleNote') : t('imageNote') }}</div>
            <div class="row mt-12">
              <button class="btn primary" @click="runDiagnose" :disabled="busy || !features">{{ busy ? t('diagnosing') : t('runDiagnose') }}</button>
              <button class="btn ghost" @click="newScan">{{ t('clear') }}</button>
            </div>
            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('extracted') }}</div>
            <div class="feature-grid" v-if="featurePreview.length">
              <div class="feature-cell" v-for="f in featurePreview" :key="f.key">
                <span class="fname">{{ lang === 'zh' ? f.zh : f.en }}</span>
                <span class="fval">{{ f.value }}</span>
              </div>
            </div>
            <div class="small faint" v-else>{{ t('noImageHint') }}</div>
          </div>

          <div class="card">
            <div class="empty" v-if="!result">
              <div class="big">◉</div>
              <div class="bold">{{ t('result') }}</div>
              <div class="small">{{ t('chooseFirst') }}</div>
            </div>
            <div v-else class="fade-in">
              <div class="result-head">
                <div v-html="UI.donut(result.top.confidence, { size: 110, stroke: 10, color: result.top.color })"></div>
                <div style="min-width:0">
                  <h3>{{ lang === 'zh' ? result.top.zh : result.top.en }}</h3>
                  <div class="row wrap mt-8">
                    <span class="chip" :class="severityClass(result.top.severity)">{{ t('severity') }}: {{ t(result.top.severity) }}</span>
                    <span class="chip accent">{{ t('confidence') }} {{ UI.pct(result.top.confidence) }}</span>
                  </div>
                  <div class="small muted mt-8">{{ lang === 'zh' ? result.summary_zh : result.summary_en }}</div>
                </div>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('top3') }}</div>
              <div class="conf-row" v-for="c in result.top3" :key="c.id">
                <span class="conf-name">{{ lang === 'zh' ? c.zh : c.en }}</span>
                <span class="bar-mini"><b :style="{ width: (c.confidence * 100) + '%', background: c.color }"></b></span>
                <span class="conf-val">{{ UI.pct(c.confidence) }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('signals') }}</div>
              <div class="tag-list">
                <span class="chip" v-for="s in result.signals" :key="s.key">{{ lang === 'zh' ? s.zh : s.en }} {{ s.value }} <b :class="s.z >= 0 ? 'ok-text' : 'danger-text'">(z {{ s.z }})</b></span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('knowledge') }}</div>
              <div class="kv small">
                <dt>{{ t('pathogen') }}</dt><dd>{{ lang === 'zh' ? result.knowledge.pathogen_zh : result.knowledge.pathogen_en }}</dd>
                <dt>{{ t('symptoms') }}</dt><dd>{{ lang === 'zh' ? result.knowledge.symptoms_zh : result.knowledge.symptoms_en }}</dd>
                <dt>{{ t('cause') }}</dt><dd>{{ lang === 'zh' ? result.knowledge.cause_zh : result.knowledge.cause_en }}</dd>
                <dt>{{ t('loss') }}</dt><dd>{{ lang === 'zh' ? result.knowledge.loss_zh : result.knowledge.loss_en }}</dd>
              </div>
              <div class="row mt-12">
                <button class="btn ghost" @click="exportResult">{{ t('export') }}</button>
                <button class="btn" @click="newScan">{{ t('newScan') }}</button>
              </div>
            </div>
          </div>
        </div>

        <div class="grid cols-2 mt-16" v-if="result">
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('pcaTitle') }}</div><div class="spacer"></div><span class="chip">{{ t('explained') }} {{ UI.pct(result.pca.explained_ratio[0]) }} / {{ UI.pct(result.pca.explained_ratio[1]) }}</span></div>
            <div class="card-sub mb-8">{{ t('pcaSub') }}</div>
            <div v-html="UI.scatter(pcaPoints, { width: 640, height: 280 })"></div>
            <div class="legend">
              <span v-for="p in prototypes" :key="p.id"><i :style="{ background: p.color }"></i>{{ lang === 'zh' ? p.zh : p.en }}</span>
              <span><i style="background:#fff"></i>{{ t('yourLeaf') }}</span>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><div class="card-title">{{ t('planTitle') }}</div><div class="spacer"></div><span class="chip ok">{{ t('organic') }}</span></div>
            <div class="plan-grid">
              <div class="plan-col">
                <div class="plan-title">{{ t('immediate') }}</div>
                <ol><li v-for="(s, i) in result.plan.immediate" :key="i">{{ lang === 'zh' ? s.zh : s.en }}</li></ol>
              </div>
              <div class="plan-col">
                <div class="plan-title">{{ t('plan7') }}</div>
                <ol><li v-for="(s, i) in result.plan.plan7" :key="i">{{ lang === 'zh' ? s.zh : s.en }}</li></ol>
              </div>
              <div class="plan-col">
                <div class="plan-title">{{ t('prevention') }}</div>
                <ol><li v-for="(s, i) in result.plan.prevention" :key="i">{{ lang === 'zh' ? s.zh : s.en }}</li></ol>
              </div>
            </div>
            <div class="divider"></div>
            <div class="small faint">{{ lang === 'zh' ? result.organic_zh : result.organic_en }}</div>
            <div class="row mt-12">
              <span class="chip">{{ t('svm') }}: {{ Object.keys(result.svm.scores).length }}</span>
              <span class="chip">{{ t('knn') }}: k={{ result.knn.k }}</span>
              <span class="chip">{{ result.keywords.join(' · ') }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 病害知识库 ================= -->
      <section v-if="page === 'library'" class="fade-in">
        <div class="page-head"><h2>{{ t('libraryTitle') }}</h2><p>{{ t('librarySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card disease-card" v-for="d in diseases" :key="d.id">
            <div class="between">
              <div class="row"><span class="dot" :style="{ background: d.color }"></span><div class="card-title">{{ lang === 'zh' ? d.zh : d.en }}</div></div>
              <div class="row">
                <span class="chip" :class="severityClass(d.severity)">{{ t(d.severity) }}</span>
                <span class="chip" :class="d.edited ? 'warn' : ''">{{ d.edited ? t('edited') : t('original') }}</span>
              </div>
            </div>
            <div class="kv small mt-12">
              <dt>{{ t('pathogen') }}</dt><dd>{{ lang === 'zh' ? d.pathogen_zh : d.pathogen_en }}</dd>
              <dt>{{ t('symptoms') }}</dt><dd>{{ lang === 'zh' ? d.symptoms_zh : d.symptoms_en }}</dd>
              <dt>{{ t('cause') }}</dt><dd>{{ lang === 'zh' ? d.cause_zh : d.cause_en }}</dd>
              <dt>{{ t('loss') }}</dt><dd>{{ lang === 'zh' ? d.loss_zh : d.loss_en }}</dd>
            </div>
            <div class="divider"></div>
            <div class="plan-grid">
              <div class="plan-col">
                <div class="plan-title">{{ t('immediate') }}</div>
                <ol><li v-for="(s, i) in d.immediate" :key="i">{{ lang === 'zh' ? s.zh : s.en }}</li></ol>
              </div>
              <div class="plan-col">
                <div class="plan-title">{{ t('plan7') }}</div>
                <ol><li v-for="(s, i) in d.plan7" :key="i">{{ lang === 'zh' ? s.zh : s.en }}</li></ol>
              </div>
              <div class="plan-col">
                <div class="plan-title">{{ t('prevention') }}</div>
                <ol><li v-for="(s, i) in d.prevention" :key="i">{{ lang === 'zh' ? s.zh : s.en }}</li></ol>
              </div>
            </div>
            <div class="row mt-12">
              <button class="btn sm" @click="useDiseaseAsSample(d)">{{ t('useSample') }}</button>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card" v-if="!history.length">
          <div class="empty"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div><button class="btn mt-12" @click="go('diagnose')">{{ t('navDiagnose') }}</button></div>
        </div>
        <div class="grid cols-2" v-else>
          <div class="card" v-for="h in history" :key="h.id">
            <div class="between">
              <div class="row"><span class="dot"></span><div class="bold">{{ lang === 'zh' ? h.top_zh : h.top_en }}</div></div>
              <span class="chip accent">{{ UI.pct(h.confidence) }}</span>
            </div>
            <div class="small muted mt-8">{{ lang === 'zh' ? h.summary_zh : h.summary_en }}</div>
            <div class="row wrap mt-12">
              <span class="chip" v-for="c in h.top3" :key="c.id">{{ c.id }} {{ UI.pct(c.confidence) }}</span>
            </div>
            <div class="between mt-12">
              <span class="tiny faint">{{ UI.fmtDate(h.created_at) }}</span>
              <div class="row">
                <button class="btn sm ghost" @click="openHistory(h)">{{ t('view') }}</button>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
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

      <!-- ================= 管理：知识库 ================= -->
      <section v-if="page === 'kb' && isAdmin" class="fade-in">
        <div class="page-head"><h2>{{ t('kbTitle') }}</h2><p>{{ t('kbSub') }}</p></div>
        <div class="card flush">
          <table class="table">
            <thead><tr><th>{{ t('navLibrary') }}</th><th>{{ t('symptoms') }}</th><th>{{ t('planTitle') }}</th><th></th></tr></thead>
            <tbody>
              <tr v-for="d in diseases" :key="d.id">
                <td><div class="row"><span class="dot" :style="{ background: d.color }"></span><b>{{ lang === 'zh' ? d.zh : d.en }}</b></div></td>
                <td class="small muted">{{ (lang === 'zh' ? d.symptoms_zh : d.symptoms_en).slice(0, 60) }}…</td>
                <td class="small faint">{{ d.immediate.length }} / {{ d.plan7.length }} / {{ d.prevention.length }}</td>
                <td class="right"><button class="btn sm" @click="openKbEditor(d)">{{ t('edit') }}</button></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </main>
  </div>
</div>
`,
    });                                                                             // 应用配置结束

    app.mount("#app");                                                              // 挂载到 #app
})();                                                                             // IIFE 结束
