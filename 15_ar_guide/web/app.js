// app.js —— “历史景点 AR 讲解员”前端单页应用（Vue 3 全局构建，零打包、离线运行）。
//
// 页面结构：
// 1. 登录 / 注册（默认英文，可切中文）；
// 2. AR 识别：取景器（canvas + 半透明信息层）+ 示例图/上传 + 特征回显 + 卷积可视化 + 识别结果；
// 3. 景点图鉴：五个杭州景点的卡片与详情弹窗（故事 / 诗词 / 典故 / 讲解词 / 朗读）；
// 4. 历史记录、设置、管理端（用户 / 审计 / 统计）。
//
// 图像处理全部在浏览器完成（web/vision.js），后端只接收特征向量，
// 因此没有图片上传、没有网络依赖，也避免了带宽与隐私问题。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const {createApp, ref, reactive, computed, onMounted, nextTick} = Vue;       // 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navGuide: "AR recognition",
            navAtlas: "Landmark atlas",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            guideTitle: "Point at a landmark",
            guideSub: "Draw or upload a photo. The browser extracts colour and edge features, the server runs a convolution demo plus KNN, and you get the story back.",
            viewfinder: "Viewfinder",
            chooseSample: "Built-in examples",
            upload: "Upload a photo",
            recognize: "Recognise",
            recognizing: "Recognising…",
            resetView: "Reset view",
            sampleHint: "Synthetic views drawn on canvas, one per landmark.",
            uploadHint: "JPG / PNG, processed locally — nothing is uploaded.",
            features: "Extracted features",
            dominant: "Dominant colour",
            brightness: "Brightness",
            edge: "Edge density",
            dim: "Vector",
            histogram: "24-bin colour histogram",
            convDemo: "Convolution + pooling demo",
            convHint: "Three 3×3 kernels, then 2×2 max pooling (7×7 maps). Blue = positive response, red = negative.",
            kernels: "Kernels",
            resultTitle: "Recognition result",
            emptyResult: "No capture yet",
            resultHint: "Pick an example on the left, then press Recognise.",
            confidence: "Confidence",
            top3: "Top 3 candidates",
            vote: "KNN vote",
            cosine: "Histogram cosine",
            lowConfidence: "Low confidence — not accepted",
            lowConfidenceHint: "The best match is below the acceptance floor. Move closer, avoid backlight, centre the building and try again.",
            predicted: "Recognised",
            notRecognised: "Not recognised",
            listen: "Listen",
            detail: "Full story",
            story: "The story",
            poem: "Poem",
            anecdotes: "Anecdotes",
            narration: "Narration script",
            close: "Close",
            readNarration: "Read narration",
            era: "Era",
            location: "Location",
            tags: "Tags",
            atlasTitle: "Landmark atlas",
            atlasSub: "Five Hangzhou landmarks with verified history, poems and anecdotes.",
            openStory: "Open story",
            gallery: "Gallery templates",
            historyTitle: "History",
            historySub: "Every recognition is stored for this account.",
            noHistory: "Nothing here yet.",
            delete: "Delete",
            deleted: "Deleted",
            saved: "Saved",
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
            comment: "Comment",
            submitFeedback: "Submit feedback",
            feedbackThanks: "Thanks — feedback saved.",
            preferences: "Preferences",
            language: "Language",
            theme: "Theme",
            dark: "Dark",
            light: "Light",
            methodTitle: "AI methods used",
            about: "About this build",
            adminUsers: "User management",
            adminUsersSub: "Create, disable, reset or delete accounts. The last administrator is protected.",
            createUser: "Create user",
            displayName: "Display name",
            role: "Role",
            adminRole: "Administrator",
            userRole: "Visitor",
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
            auditAction: "Action",
            detailLabel: "Detail",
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
            authTitle: "The building tells its own story — if you point at it correctly.",
            authSub: "Colour histograms, edge detection, convolution and KNN work together offline: draw or upload a photo and the guide answers in under a second.",
            authPoint1: "24-bin colour histogram + dominant colour",
            authPoint2: "conv2d + max-pooling visualised live",
            authPoint3: "Weighted KNN over 30 gallery templates",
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
            welcomeUser: "Signed in as",
            speechUnsupported: "This browser has no speech synthesis.",
            kpiLandmarks: "Landmarks",
            kpiGallery: "Gallery templates",
            kpiDim: "Feature dimension",
            kpiFloor: "Acceptance floor",
            arTitle: "AR overlay",
            scanning: "scanning…",
            canvasOk: "Canvas ready",
            capture: "Current capture",
            fileLabel: "Photo",
            lowTag: "low",
            confidenceNote: "Confidence = 65% KNN vote share + 35% histogram cosine.",
            storyOf: "Story of",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navGuide: "AR 识别",
            navAtlas: "景点图鉴",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            guideTitle: "把镜头对准景点",
            guideSub: "画一张或用照片上传：浏览器提取颜色与边缘特征，服务端跑卷积演示与 KNN，再把故事讲给你听。",
            viewfinder: "取景器",
            chooseSample: "内置示例",
            upload: "上传照片",
            recognize: "开始识别",
            recognizing: "识别中…",
            resetView: "重置画面",
            sampleHint: "五个示例图由 canvas 按景点调色板现场绘制。",
            uploadHint: "支持 JPG/PNG，完全本地处理，不会上传原图。",
            features: "提取到的特征",
            dominant: "主色",
            brightness: "亮度",
            edge: "边缘密度",
            dim: "特征维度",
            histogram: "24 桶颜色直方图",
            convDemo: "卷积 + 池化演示",
            convHint: "三个 3×3 卷积核，再 2×2 最大池化（7×7 特征图）。蓝色为正向响应，红色为负向响应。",
            kernels: "卷积核",
            resultTitle: "识别结果",
            emptyResult: "还没有取景",
            resultHint: "先在左侧选一个示例，然后点击“开始识别”。",
            confidence: "置信度",
            top3: "候选前三名",
            vote: "KNN 票数",
            cosine: "直方图余弦",
            lowConfidence: "置信度过低，不予采信",
            lowConfidenceHint: "最高匹配低于接受阈值。请靠近、避免逆光、让建筑居中后重试。",
            predicted: "识别为",
            notRecognised: "未能识别",
            listen: "朗读",
            detail: "完整故事",
            story: "景点故事",
            poem: "诗词",
            anecdotes: "历史典故",
            narration: "讲解词",
            close: "关闭",
            readNarration: "朗读讲解词",
            era: "年代",
            location: "位置",
            tags: "标签",
            atlasTitle: "景点图鉴",
            atlasSub: "五个杭州景点，含经过核对的历史、诗词与典故。",
            openStory: "查看故事",
            gallery: "模板数量",
            historyTitle: "历史记录",
            historySub: "每次识别都会保存在当前账号下。",
            noHistory: "暂无记录。",
            delete: "删除",
            deleted: "已删除",
            saved: "已保存",
            settingsTitle: "设置",
            settingsSub: "账号、偏好与本地数据。",
            account: "账号",
            changePassword: "修改密码",
            oldPassword: "当前密码",
            newPassword: "新密码（至少 6 位）",
            updatePassword: "更新密码",
            passwordUpdated: "密码已更新，其它会话已被强制下线。",
            feedback: "体验反馈",
            rating: "评分",
            comment: "建议",
            submitFeedback: "提交反馈",
            feedbackThanks: "感谢反馈，已保存。",
            preferences: "偏好设置",
            language: "语言",
            theme: "主题",
            dark: "深色",
            light: "浅色",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            adminUsers: "用户管理",
            adminUsersSub: "创建、停用、重置或删除账号；最后一个管理员受保护。",
            createUser: "新建用户",
            displayName: "显示名",
            role: "角色",
            adminRole: "管理员",
            userRole: "游客",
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
            auditAction: "动作",
            detailLabel: "详情",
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
            authTitle: "只要对准它，建筑就会自己讲故事。",
            authSub: "颜色直方图、边缘检测、卷积与 KNN 全部离线协作：画一张或上传一张照片，一秒内给出答案。",
            authPoint1: "24 桶颜色直方图 + 主色",
            authPoint2: "conv2d + 最大池化的实时可视化",
            authPoint3: "30 个模板向量的加权 KNN",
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
            welcomeUser: "当前登录",
            speechUnsupported: "当前浏览器不支持语音合成。",
            kpiLandmarks: "景点数量",
            kpiGallery: "模板数量",
            kpiDim: "特征维度",
            kpiFloor: "接受阈值",
            arTitle: "AR 叠加",
            scanning: "识别中…",
            canvasOk: "画布就绪",
            capture: "当前取景",
            fileLabel: "照片",
            lowTag: "低",
            confidenceNote: "置信度 = 65% KNN 票数占比 + 35% 直方图余弦。",
            storyOf: "景点故事：",
        },
    };                                                                             // 字典结束

    const SIZE = 320;                                                              // 画布边长，与 vision.js 保持一致

    const app = createApp({                                                        // 创建应用
        setup() {                                                                    // 组合式 API 入口
            // ------------------------------ 基础状态
            const meta = ref({
                name_en: "AR Heritage Guide", name_zh: "历史景点 AR 讲解员",
                tagline_en: "", tagline_zh: "", methods: [], port: 17845, version: "1.0.0"
            });  // 元信息兜底
            const lang = ref(UI.getLang("en"));                                         // 语言
            const theme = ref(UI.getTheme());                                           // 主题
            const user = ref(null);                                                     // 当前用户
            const page = ref("guide");                                                  // 当前页面
            const authMode = ref("login");                                              // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                                // 认证忙碌

            // ------------------------------ 识别状态
            const canvas = ref(null);                                                   // canvas DOM 引用
            const fileInput = ref(null);                                                // 隐藏的文件输入
            const landmarks = ref([]);                                                  // 景点列表
            const sampleIndex = ref(0);                                                 // 当前示例下标
            const filename = ref("");                                                   // 当前文件名/来源
            const features = ref(null);                                                 // 最近一次提取的特征
            const result = ref(null);                                                   // 识别结果
            const busy = ref(false);                                                    // 识别中
            const detail = ref(null);                                                   // 当前景点的完整资料
            const summary = ref(null);                                                  // 概览指标

            // ------------------------------ 历史 / 管理状态
            const history = ref({items: [], guest: true});                            // 识别历史
            const users = ref([]);                                                      // 用户列表
            const userStats = ref({});                                                  // 用户统计
            const audit = ref([]);                                                      // 审计
            const stats = ref(null);                                                    // 仪表盘统计
            const pwdForm = reactive({old_password: "", new_password: ""});            // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                       // 反馈表单

            // ------------------------------ 工具函数
            const t = function (key) {                                                  // 翻译
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 三级回退
            };
            const localText = function (en, zh) {
                return lang.value === "zh" ? zh : en;
            };  // 二选一文本
            const initials = function (name) {
                return UI.initials(name);
            };              // 头像首字母

            // ------------------------------ 计算属性
            const pageTitle = computed(function () {                                     // 顶栏标题
                const map = {
                    guide: "guideTitle", atlas: "atlasTitle", history: "historyTitle",
                    settings: "settingsTitle", users: "adminUsers", audit: "adminAudit", stats: "adminStats"
                };  // 页面 -> 键
                return t(map[page.value] || "guideTitle");                                  // 返回文案
            });
            const isAdmin = computed(function () {                                        // 是否管理员
                return !!user.value && user.value.role === "admin";                          // 角色判断
            });
            const navGroups = computed(function () {                                      // 侧边导航
                const groups = [{
                    label: t("navGuide"), items: [
                        {id: "guide", icon: "◎", key: "navGuide"},                              // AR 识别
                        {id: "atlas", icon: "❖", key: "navAtlas"},                              // 图鉴
                        {id: "history", icon: "◷", key: "navHistory"},                          // 历史
                    ]
                }];                                                                        // 第一组结束
                if (isAdmin.value) {                                                         // 管理员组
                    groups.push({
                        label: t("navAdmin"), items: [
                            {id: "users", icon: "☷", key: "navUsers"},
                            {id: "audit", icon: "☰", key: "navAudit"},
                            {id: "stats", icon: "◔", key: "navStats"},
                        ]
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置
                return groups;                                                               // 返回
            });
            const arLandmark = computed(function () {                                      // 当前识别到的景点（用于 AR 卡）
                if (!result.value || !result.value.predicted) {
                    return null;
                }               // 未识别
                return landmarks.value.find(function (l) {
                    return l.id === result.value.predicted;
                }) || null;  // 查找
            });
            const arPoemLine = computed(function () {                                      // AR 卡上的第一句诗
                if (!detail.value || !detail.value.poem) {
                    return "";
                }                      // 无资料
                const lines = lang.value === "zh" ? detail.value.poem.lines_zh : detail.value.poem.lines_en;  // 按语言
                return (lines && lines[0]) || "";                                            // 取第一句
            });
            const topMax = computed(function () {                                          // 最高置信度（用于画布角标）
                return result.value && result.value.top.length ? result.value.top[0].confidence : 0;  // 取值
            });
            const convMaps = computed(function () {                                        // 卷积特征图（扁平化便于渲染）
                if (!result.value || !result.value.conv) {
                    return [];
                }                      // 无结果
                return result.value.conv.maps.map(function (m) {                            // 逐张图
                    const flat = [];                                                          // 扁平数组
                    m.values.forEach(function (row) {
                        row.forEach(function (v) {
                            flat.push(v);
                        });
                    });  // 拉平
                    return {name: m.name, values: flat, size: m.shape};                     // 返回结构
                });
            });
            const histogramChart = computed(function () {                                  // 24 桶直方图
                if (!features.value || !features.value.histogram) {
                    return "";
                }             // 无特征
                const bins = features.value.histogram.map(function (v, i) {                  // 转成柱状图数据
                    const channel = i < 8 ? "R" : (i < 16 ? "G" : "B");                        // 通道名
                    return {label: channel + (i % 8), value: Math.round(v * 1000)};           // 用千分比放大便于观看
                });
                return UI.barChart(bins, {width: 660, height: 180});                        // 画图
            });

            // ------------------------------ 通用方法
            function toggleLang() {                                                        // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                              // 取反
                UI.setLang(lang.value);                                                      // 保存
                document.documentElement.setAttribute("lang", lang.value);                    // 更新 html lang
            }

            function toggleTheme() {                                                       // 切换主题
                theme.value = theme.value === "dark" ? "light" : "dark";                     // 取反
                UI.setTheme(theme.value);                                                    // 应用
            }

            function go(target) {                                                          // 页面跳转
                page.value = target;                                                         // 设置当前页
                if (target === "history") {
                    loadHistory();
                }                                 // 历史
                if (target === "users") {
                    loadUsers();
                }                                     // 用户
                if (target === "audit") {
                    loadAudit();
                }                                     // 审计
                if (target === "stats") {
                    loadStats();
                }                                     // 统计
                if (target === "guide") {
                    nextTick(function () {
                        drawSample(sampleIndex.value);
                    });
                }  // 回到识别页重绘示例
                window.scrollTo({top: 0, behavior: "smooth"});                              // 回顶部
            }

            function hexToSoft(hex) {                                                       // 主题色转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                              // 匹配
                if (!m) {
                    return "rgba(161,98,7,0.16)";
                }                                    // 兜底
                const n = parseInt(m[1], 16);                                                // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                   // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.16)";                            // 淡色
            }

            // ------------------------------ 语音
            function speak(text) {                                                         // 朗读文本
                if (!text) {
                    return;
                }                                                        // 空文本
                if (!("speechSynthesis" in window)) {                                         // 不支持
                    UI.toast(t("speechUnsupported"), "warn");                                   // 提示
                    return;                                                                     // 结束
                }
                window.speechSynthesis.cancel();                                               // 取消上一段
                const utter = new SpeechSynthesisUtterance(text);                              // 新建朗读
                utter.lang = lang.value === "zh" ? "zh-CN" : "en-US";                           // 语言
                utter.rate = 0.95;                                                             // 语速
                window.speechSynthesis.speak(utter);                                           // 播放
            }

            function stopSpeaking() {                                                        // 停止朗读
                if ("speechSynthesis" in window) {
                    window.speechSynthesis.cancel();
                }           // 取消
            }

            // ------------------------------ 认证
            async function submitAuth() {                                                    // 登录 / 注册
                authBusy.value = true;                                                         // 忙碌
                try {
                    const path = authMode.value === "login" ? "/api/auth/login" : "/api/auth/register";  // 接口
                    const body = authMode.value === "login"                                       // 请求体
                        ? {username: authForm.username, password: authForm.password}
                        : {
                            username: authForm.username,
                            password: authForm.password,
                            display_name: authForm.display_name
                        };
                    const data = await UI.post(path, body);                                        // 请求
                    UI.setToken(data.token);                                                       // 存令牌
                    await afterLogin(data.user);                                                    // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                              // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                     // 错误
                finally {
                    authBusy.value = false;
                }                                               // 收尾
            }

            async function afterLogin(userData) {                                               // 登录后初始化
                user.value = userData;                                                            // 保存用户
                page.value = "guide";                                                             // 默认页
                await loadLandmarks();                                                            // 拉景点
                loadSummary();                                                                    // 概览
                await nextTick();                                                                 // 等 DOM
                drawSample(0);                                                                    // 画第一个示例
            }

            async function logout() {                                                           // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略 */
                }             // 通知后端
                UI.setToken("");                                                                  // 清令牌
                user.value = null;                                                                // 清用户
                result.value = null;                                                              // 清结果
                stopSpeaking();                                                                   // 停止朗读
                page.value = "guide";                                                             // 回默认页
            }

            function handleUnauthorized() {                                                     // 401
                user.value = null;                                                                // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                                // 提示
            }

            // ------------------------------ 图像与识别
            async function loadLandmarks() {                                                    // 拉景点列表
                try {
                    const data = await UI.get("/api/engine/landmarks");                             // 请求
                    landmarks.value = data.landmarks;                                               // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                      // 错误
            }

            async function loadSummary() {                                                      // 概览指标
                try {
                    summary.value = await UI.get("/api/engine/summary");
                }                       // 请求
                catch (e) { /* 忽略 */
                }                                                           // 静默
            }

            function drawSample(index) {                                                        // 绘制内置示例
                if (!canvas.value || !landmarks.value.length) {
                    return;
                }                          // 还没准备好
                const safe = Math.max(0, Math.min(index, landmarks.value.length - 1));              // 夹取下标
                sampleIndex.value = safe;                                                           // 记录
                const landmark = landmarks.value[safe];                                             // 取景点
                if (!window.Vision) {
                    UI.toast("vision.js not loaded", "error");
                    return;
                }           // 模块缺失保护
                window.Vision.drawSample(canvas.value, landmark);                                    // 画图
                filename.value = "sample · " + landmark.name_en;                                     // 标记来源
                features.value = null;                                                               // 清旧特征
                result.value = null;                                                                 // 清旧结果
                detail.value = null;                                                                 // 清旧详情
            }

            function triggerUpload() {                                                           // 打开文件选择
                if (fileInput.value) {
                    fileInput.value.click();
                }                                   // 触发隐藏 input
            }

            function onFile(event) {                                                             // 读取上传的图片
                const file = event.target.files && event.target.files[0];                           // 取文件
                if (!file) {
                    return;
                }                                                              // 没选
                if (!/^image\//.test(file.type)) {                                                  // 类型校验
                    UI.toast(t("uploadHint"), "warn");                                                // 提示
                    return;                                                                           // 结束
                }
                const reader = new FileReader();                                                     // 本地读取
                reader.onload = function () {                                                        // 读完后
                    const img = new Image();                                                           // 新建图像
                    img.onload = function () {                                                         // 加载完成
                        const element = canvas.value;                                                    // canvas
                        element.width = SIZE;
                        element.height = SIZE;                                     // 统一尺寸
                        const ctx = element.getContext("2d", {willReadFrequently: true});               // 上下文
                        const scale = Math.max(SIZE / img.width, SIZE / img.height);                      // cover 缩放
                        const w = img.width * scale, h = img.height * scale;                              // 目标尺寸
                        ctx.drawImage(img, (SIZE - w) / 2, (SIZE - h) / 2, w, h);                          // 居中裁剪绘制
                        filename.value = file.name;                                                       // 记录文件名
                        features.value = null;                                                            // 清旧特征
                        result.value = null;                                                              // 清旧结果
                        detail.value = null;                                                              // 清旧详情
                    };
                    img.src = reader.result;                                                            // 触发加载
                };
                reader.readAsDataURL(file);                                                           // 读取为 DataURL
                event.target.value = "";                                                              // 允许重复选同一文件
            }

            async function recognize() {                                                            // 执行识别
                if (!canvas.value) {
                    return;
                }                                                        // 无画布
                if (!window.Vision) {
                    UI.toast("vision.js not loaded", "error");
                    return;
                }            // 模块缺失
                busy.value = true;                                                                    // 忙碌
                try {
                    const payload = window.Vision.extract(canvas.value);                                 // 提取特征
                    payload.filename = filename.value || "canvas capture";                               // 附加来源
                    features.value = payload;                                                            // 回显特征
                    const data = await UI.post("/api/engine/recognize", payload);                         // 请求后端
                    result.value = data;                                                                  // 保存结果
                    if (data.predicted) {                                                                // 识别成功
                        await loadDetail(data.predicted);                                                   // 拉取详情供 AR 卡片使用
                        UI.toast(t("predicted") + ": " + localText(data.predicted_en, data.predicted_zh), "ok");  // 提示
                    } else {                                                                             // 低置信
                        detail.value = null;                                                                // 清详情
                        UI.toast(t("notRecognised"), "warn");                                                // 提示
                    }
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                           // 错误
                finally {
                    busy.value = false;
                }                                                          // 收尾
            }

            async function loadDetail(id) {                                                            // 拉景点详情
                try {
                    detail.value = await UI.get("/api/engine/landmarks/" + encodeURIComponent(id));        // 请求
                } catch (e) {
                    detail.value = null;
                }                                                     // 失败置空
            }

            async function openStory(id) {                                                             // 详情弹窗
                try {
                    const item = await UI.get("/api/engine/landmarks/" + encodeURIComponent(id));          // 请求
                    detail.value = item;                                                                    // 同步到状态
                    const poem = item.poem || {};                                                            // 诗词
                    const lines = (lang.value === "zh" ? poem.lines_zh : poem.lines_en) || [];               // 诗句
                    const anecdotes = (item.anecdotes || []).map(function (a) {                              // 典故列表
                        return '<li>' + UI.escape(lang.value === "zh" ? a.zh : a.en) + '</li>';                // 转义
                    }).join("");                                                                             // 拼接
                    UI.modal({                                                                               // 打开弹窗
                        title: localText(item.name_en, item.name_zh),                                          // 标题
                        wide: true,                                                                            // 宽版
                        html: '<div class="story-block">' +
                            '<div class="row"><span class="chip accent">' + UI.escape(lang.value === "zh" ? item.era_zh : item.era_en) + '</span>' +
                            '<span class="chip">' + UI.escape(lang.value === "zh" ? item.location_zh : item.location_en) + '</span></div>' +
                            '<h4 class="mt-16">' + t("story") + '</h4><p>' + UI.escape(lang.value === "zh" ? item.story_zh : item.story_en) + '</p>' +
                            '<h4>' + t("poem") + '</h4><div class="poem"><div class="poem-title">' + UI.escape(lang.value === "zh" ? poem.title_zh : poem.title_en) +
                            ' · ' + UI.escape(lang.value === "zh" ? poem.author_zh : poem.author_en) + '</div>' +
                            lines.map(function (l) {
                                return '<div class="poem-line">' + UI.escape(l) + '</div>';
                            }).join("") + '</div>' +
                            '<h4>' + t("anecdotes") + '</h4><ul class="anecdotes">' + anecdotes + '</ul>' +
                            '<h4>' + t("narration") + '</h4><p class="muted">' + UI.escape(lang.value === "zh" ? item.narration_zh : item.narration_en) + '</p>' +
                            '</div>',                                                                        // 正文 HTML
                        actions: [                                                                             // 按钮
                            {
                                id: "read", label: t("readNarration"), kind: "ghost", onClick: function () {
                                    speak(lang.value === "zh" ? item.narration_zh : item.narration_en);
                                    return false;
                                }
                            },
                            {id: "close", label: t("close"), kind: "primary"},                                  // 关闭
                        ],
                    });
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                              // 错误
            }

            function speakNarration() {                                                                   // 朗读当前景点讲解词
                const item = detail.value || arLandmark.value;                                              // 优先详情
                if (!item) {
                    UI.toast(t("notRecognised"), "warn");
                    return;
                }                                 // 无内容
                speak(lang.value === "zh" ? (item.narration_zh || item.story_zh) : (item.narration_en || item.story_en));  // 朗读
            }

            function convColor(value) {                                                                   // 卷积特征图配色
                const v = Math.max(-1, Math.min(1, Number(value) || 0));                                     // 夹到 -1~1
                if (v >= 0) {
                    return "rgba(14,165,233," + (0.12 + 0.8 * v).toFixed(2) + ")";
                }               // 正向：蓝
                return "rgba(220,38,38," + (0.12 + 0.8 * -v).toFixed(2) + ")";                                // 负向：红
            }

            function swatch(rgb) {                                                                        // 主色色块样式
                const c = rgb || [0, 0, 0];                                                                  // 兜底
                return {background: "rgb(" + c[0] + "," + c[1] + "," + c[2] + ")"};                         // 内联样式
            }

            // ------------------------------ 历史
            async function loadHistory() {                                                                 // 拉识别历史
                try {
                    history.value = await UI.get("/api/engine/history");
                }                                  // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                   // 错误
            }

            async function deleteRecord(item) {                                                             // 删除记录
                const ok = await UI.confirm(t("delete"), t("delete") + " #" + item.id + "?");                  // 确认
                if (!ok) {
                    return;
                }                                                                           // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                                      // 删除
                    history.value.items = history.value.items.filter(function (r) {
                        return r.id !== item.id;
                    });   // 本地移除
                    UI.toast(t("deleted"), "ok");                                                                  // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                     // 错误
            }

            // ------------------------------ 设置 / 管理
            async function updatePassword() {                                                                  // 改密
                if (!pwdForm.old_password || pwdForm.new_password.length < 6) {                                    // 校验
                    UI.toast(t("newPassword"), "warn");                                                             // 提示
                    return;                                                                                         // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                                      // 请求
                    UI.setToken(data.token);                                                                        // 更新令牌
                    pwdForm.old_password = "";
                    pwdForm.new_password = "";                                            // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                       // 错误
            }

            async function submitFeedback() {                                                                    // 反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});            // 请求
                    feedback.comment = "";                                                                             // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                                               // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                         // 错误
            }

            async function loadUsers() {                                                                          // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                                                     // 请求
                    users.value = data.users;
                    userStats.value = data.stats;                                             // 保存
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                        // 错误
            }

            async function createUser() {                                                                          // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};                       // 暂存
                const id = await UI.modal({                                                                           // 弹窗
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
                }                                                                        // 取消
                try {
                    await UI.post("/api/admin/users", payload);                                                        // 请求
                    UI.toast(t("userCreated"), "ok");                                                                   // 提示
                    await loadUsers();                                                                                  // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                          // 错误
            }

            async function toggleActive(u) {                                                                         // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});                                    // 请求
                    await loadUsers();                                                                                    // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                            // 错误
            }

            async function resetUserPassword(u) {                                                                     // 重置密码
                const value = await UI.prompt(t("resetPwd"), t("newPassword"), "");                                      // 输入
                if (!value) {
                    return;
                }                                                                                  // 取消
                try {
                    await UI.post("/api/admin/users/" + u.id + "/reset", {password: value});                             // 请求
                    UI.toast(t("saved"), "ok");                                                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                             // 错误
            }

            async function deleteUser(u) {                                                                            // 删除用户
                const ok = await UI.confirm(t("deleteUser"), t("confirmDelete"));                                        // 确认
                if (!ok) {
                    return;
                }                                                                                     // 取消
                try {
                    await UI.del("/api/admin/users/" + u.id);                                                              // 请求
                    await loadUsers();                                                                                      // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                            // 错误
            }

            async function loadAudit() {                                                                                // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                }                                        // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                               // 错误
            }

            async function exportAudit() {                                                                              // 导出 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {headers: {Authorization: "Bearer " + UI.getToken()}});  // 带令牌
                    const blob = await resp.blob();                                                                          // 二进制
                    const url = URL.createObjectURL(blob);                                                                   // 临时地址
                    const a = document.createElement("a");                                                                   // 链接
                    a.href = url;
                    a.download = "audit.csv";
                    a.click();                                                       // 下载
                    URL.revokeObjectURL(url);                                                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                                                              // 错误
            }

            async function loadStats() {                                                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                }                                                    // 请求
                catch (e) {
                    UI.toast(e.message, "error");
                }                                                                // 错误
            }

            function actionBars() {                                                                                      // 动作分布
                if (!stats.value) {
                    return "";
                }                                                                            // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {
                    return {label: a.action, value: a.c};
                });  // 转换
                return UI.barChart(items, {width: 640, height: 230});                                                      // 画图
            }

            // ------------------------------ 初始化
            onMounted(async function () {                                                                                 // 挂载后
                UI.onUnauthorized = handleUnauthorized;                                                                     // 401 回调
                UI.setTheme(theme.value);                                                                                   // 主题
                document.documentElement.setAttribute("lang", lang.value);                                                   // 语言
                try {
                    const m = await UI.get("/api/meta");                                                                      // 元信息
                    meta.value = m;                                                                                           // 保存
                    document.title = localText(m.name_en, m.name_zh);                                                          // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#a16207");                              // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#0ea5e9");                           // 辅色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));                            // 淡底
                } catch (e) { /* 忽略 */
                }
                if (UI.getToken()) {                                                                                         // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                                                                 // 校验
                        await afterLogin(me.user);                                                                                // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                                                            // 失效清除
                }
            });

            // ------------------------------ 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                canvas, fileInput, landmarks, sampleIndex, filename, features, result, busy, // 识别
                detail, summary, history, users, userStats, audit, stats, pwdForm, feedback,  // 数据
                navGroups, pageTitle, isAdmin, arLandmark, arPoemLine, topMax, convMaps,      // 计算属性
                histogramChart, SIZE,                                                          // 常量与图表
                toggleLang, toggleTheme, go, initials, localText,                              // 工具
                submitAuth, logout, speak, stopSpeaking,                                       // 认证 / 语音
                loadLandmarks, loadSummary, drawSample, triggerUpload, onFile, recognize,       // 图像 / 识别
                loadDetail, openStory, speakNarration, convColor, swatch,                       // 展示
                loadHistory, deleteRecord, updatePassword, submitFeedback,                       // 历史 / 设置
                loadUsers, createUser, toggleActive, resetUserPassword, deleteUser,              // 管理
                loadAudit, exportAudit, loadStats, actionBars,                                    // 管理
            };                                                                                   // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">AG</div>
      <div><div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div><div class="brand-sub">Introduction to AI · Practice 15</div></div>
    </div>
    <div>
      <h1>{{ t('authTitle') }}</h1>
      <p>{{ t('authSub') }}</p>
      <div class="auth-points">
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint1') }}</b><br><span class="small faint">{{ t('features') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint2') }}</b><br><span class="small faint">{{ t('convHint') }}</span></div></div>
        <div class="auth-point"><span class="dot" style="margin-top:7px"></span><div><b>{{ t('authPoint3') }}</b><br><span class="small faint">{{ t('confidenceNote') }}</span></div></div>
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
      <div class="brand-mark">AG</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 15 · AR guide</div>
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
      <!-- ================= AR 识别 ================= -->
      <section v-if="page === 'guide'" class="fade-in">
        <div class="page-head"><h2>{{ t('guideTitle') }}</h2><p>{{ t('guideSub') }}</p></div>

        <div class="grid cols-4 mb-16">
          <div class="stat"><div class="k">{{ t('kpiLandmarks') }}</div><div class="v">{{ summary ? summary.landmarks : '-' }}</div><div class="d">{{ t('atlasTitle') }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiGallery') }}</div><div class="v">{{ summary ? summary.gallery : '-' }}</div><div class="d">{{ t('gallery') }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiDim') }}</div><div class="v">{{ summary ? summary.feature_dim : '-' }}</div><div class="d">{{ t('features') }}</div></div>
          <div class="stat"><div class="k">{{ t('kpiFloor') }}</div><div class="v">{{ summary ? Math.round(summary.confidence_floor * 100) : '-' }}<span class="small faint">%</span></div><div class="d">{{ t('confidence') }}</div></div>
        </div>

        <div class="grid side">
          <!-- 左：取景器 -->
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('viewfinder') }}</div>
              <div class="spacer"></div>
              <span class="chip">{{ filename || t('canvasOk') }}</span>
            </div>
            <div class="ar-frame">
              <canvas ref="canvas" class="ar-canvas"></canvas>
              <div class="ar-scan" :class="{ run: busy }"></div>
              <span class="ar-corner tl"></span><span class="ar-corner tr"></span>
              <span class="ar-corner bl"></span><span class="ar-corner br"></span>
              <div class="ar-badge" v-if="result">{{ Math.round(topMax * 100) }}%</div>
              <div class="ar-card" v-if="arLandmark">
                <div class="ar-kicker">{{ localText(arLandmark.era_en, arLandmark.era_zh) }}</div>
                <div class="ar-name">{{ localText(arLandmark.name_en, arLandmark.name_zh) }}</div>
                <div class="ar-meta">{{ localText(arLandmark.location_en, arLandmark.location_zh) }}</div>
                <div class="ar-poem" v-if="arPoemLine">{{ arPoemLine }}</div>
              </div>
            </div>

            <div class="row wrap mt-12">
              <button class="btn primary" @click="recognize" :disabled="busy">{{ busy ? t('recognizing') : t('recognize') }}</button>
              <button class="btn" @click="triggerUpload">{{ t('upload') }}</button>
              <button class="btn ghost" @click="drawSample(sampleIndex)">{{ t('resetView') }}</button>
              <button class="btn ghost" @click="speakNarration">{{ t('listen') }}</button>
              <input ref="fileInput" type="file" accept="image/*" class="hidden-file" @change="onFile" />
            </div>
            <div class="small faint mt-8">{{ t('uploadHint') }}</div>

            <div class="divider"></div>
            <div class="card-title mb-8">{{ t('chooseSample') }}</div>
            <div class="samples">
              <button class="sample" v-for="(l, i) in landmarks" :key="l.id" :class="{ on: sampleIndex === i }" @click="drawSample(i)">
                <span class="sample-dot" :style="swatch(l.palette)"></span>{{ localText(l.name_en, l.name_zh) }}
              </button>
            </div>
            <div class="small faint">{{ t('sampleHint') }}</div>
          </div>

          <!-- 右：结果 -->
          <div class="col" style="gap:16px">
            <div class="card">
              <div class="card-head">
                <div class="card-title">{{ t('resultTitle') }}</div>
                <div class="spacer"></div>
                <span class="chip" :class="result && !result.low_confidence ? 'ok' : 'warn'" v-if="result">
                  {{ result.low_confidence ? t('lowConfidence') : t('predicted') }}
                </span>
              </div>
              <div class="empty" v-if="!result">
                <div class="big">◎</div>
                <div class="bold">{{ t('emptyResult') }}</div>
                <div class="small">{{ t('resultHint') }}</div>
              </div>
              <div v-else>
                <div class="verdict" v-if="!result.low_confidence">
                  <div class="verdict-name">{{ localText(result.predicted_en, result.predicted_zh) }}</div>
                  <div class="verdict-meta">{{ t('confidence') }} {{ Math.round(topMax * 100) }}% · {{ result.latency_ms }} ms</div>
                  <div class="row mt-8">
                    <button class="btn sm" @click="openStory(result.predicted)">{{ t('detail') }}</button>
                    <button class="btn sm ghost" @click="speakNarration">{{ t('listen') }}</button>
                  </div>
                </div>
                <div class="warn-box" v-else>
                  <div class="bold">{{ t('lowConfidence') }}</div>
                  <div class="small">{{ t('lowConfidenceHint') }}</div>
                </div>

                <div class="divider"></div>
                <div class="card-title mb-8">{{ t('top3') }}</div>
                <div class="cand" v-for="c in result.top" :key="c.landmark_id">
                  <div class="between">
                    <span class="bold small">{{ localText(c.name_en, c.name_zh) }}</span>
                    <span class="small mono">{{ Math.round(c.confidence * 100) }}%</span>
                  </div>
                  <div class="bar"><i :style="{ width: (c.confidence * 100) + '%' }"></i></div>
                  <div class="tiny faint">{{ t('vote') }} {{ Math.round(c.vote_share * 100) }}% · {{ t('cosine') }} {{ c.cosine.toFixed(2) }}</div>
                </div>
                <div class="hint mt-8">{{ lang === 'zh' ? result.explain_zh : result.explain_en }}</div>
              </div>
            </div>

            <div class="card" v-if="features">
              <div class="card-title mb-8">{{ t('features') }}</div>
              <div class="row wrap small">
                <span class="chip"><i class="swatch" :style="swatch(features.dominant)"></i>{{ t('dominant') }} {{ features.dominant.join(',') }}</span>
                <span class="chip">{{ t('brightness') }} {{ (features.brightness * 100).toFixed(0) }}%</span>
                <span class="chip">{{ t('edge') }} {{ (features.edge_density * 100).toFixed(0) }}%</span>
                <span class="chip">{{ t('dim') }} {{ result ? result.features.vector_dim : '-' }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('histogram') }}</div>
              <div v-html="histogramChart"></div>
            </div>
          </div>
        </div>

        <div class="card mt-16" v-if="result">
          <div class="card-head">
            <div class="card-title">{{ t('convDemo') }}</div>
            <div class="spacer"></div>
            <span class="tiny faint">{{ t('convHint') }}</span>
          </div>
          <div class="conv-row">
            <div class="conv" v-for="m in convMaps" :key="m.name">
              <div class="tiny faint">{{ m.name }} · {{ m.size[0] }}×{{ m.size[1] }}</div>
              <div class="conv-grid">
                <span v-for="(v, i) in m.values" :key="i" :style="{ background: convColor(v) }"></span>
              </div>
            </div>
            <div class="conv-meta">
              <div class="small bold">{{ t('kernels') }}</div>
              <div class="mono tiny" v-for="(k, name) in result.conv.kernels" :key="name">{{ name }}: {{ JSON.stringify(k) }}</div>
              <div class="small faint mt-8">{{ t('confidenceNote') }}</div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 景点图鉴 ================= -->
      <section v-if="page === 'atlas'" class="fade-in">
        <div class="page-head"><h2>{{ t('atlasTitle') }}</h2><p>{{ t('atlasSub') }}</p></div>
        <div class="grid cols-3">
          <div class="card atlas-card" v-for="l in landmarks" :key="l.id" @click="openStory(l.id)">
            <div class="atlas-head">
              <span class="atlas-swatch" :style="swatch(l.palette)"></span>
              <div>
                <div class="bold">{{ localText(l.name_en, l.name_zh) }}</div>
                <div class="tiny faint">{{ localText(l.era_en, l.era_zh) }}</div>
              </div>
            </div>
            <div class="small muted mt-8">{{ localText(l.story_en, l.story_zh) }}</div>
            <div class="tag-list mt-12">
              <span class="chip" v-for="(tag, i) in l.tags" :key="i">{{ tag }}</span>
            </div>
            <div class="right mt-12"><span class="tiny hl">{{ t('openStory') }} →</span></div>
          </div>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="card">
          <div class="empty" v-if="!history.items.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
          <div class="timeline" v-else>
            <div class="tl-item" v-for="h in history.items" :key="h.id">
              <div class="between">
                <div class="t">{{ UI.fmtDate(h.at) }} · {{ h.payload.filename }}</div>
                <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
              </div>
              <div class="c">
                <span class="chip" :class="h.payload.low_confidence ? 'warn' : 'ok'">
                  {{ h.payload.low_confidence ? t('notRecognised') : (lang === 'zh' ? h.payload.predicted_zh : h.payload.predicted_en) }}
                </span>
                {{ Math.round((h.payload.confidence || 0) * 100) }}%
              </div>
              <div class="tiny faint">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}</div>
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
            <thead><tr><th>{{ t('time') }}</th><th>{{ t('user') }}</th><th>{{ t('auditAction') }}</th><th>{{ t('detailLabel') }}</th></tr></thead>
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
})();                                                                              // IIFE 结束
