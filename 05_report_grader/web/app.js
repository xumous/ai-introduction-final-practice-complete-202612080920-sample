// app.js —— “智能实验报告批改系统”前端单页应用（Vue 3 全局构建，无需打包工具）。
//
// 结构：
// 1. 双语字典 T（默认英文，右上角一键切换中文）；
// 2. 内置演示报告（与后端样本库不重复，避免演示时触发“高度雷同”提示）；
// 3. Vue 应用：登录 / 单份批改 / 批量批改 / 量规编辑器 / 样本库 / 历史 / 设置 / 管理端；
// 4. 所有请求走 UI.request，统一处理令牌、错误与 401。
//
// 为什么用 in-DOM 模板：单文件组件需要 Node 构建链，而本项目要求“双击 EXE 即可运行”，
// 因此模板直接写成字符串，由本地 vue.global.prod.js 的运行时编译器解析。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式，提前暴露拼写错误

    const {createApp, ref, reactive, computed, onMounted} = Vue;                  // 解构 Vue 组合式 API

    // ---------------------------------------------------------------- 双语字典
    const T = {                                                                    // 字典根对象
        en: {                                                                        // 英文（默认）
            cancel: "Cancel",
            navGrade: "Grade a report",
            navBatch: "Batch grading",
            navRubric: "Rubric",
            navSamples: "Graded samples",
            navHistory: "History",
            navSettings: "Settings",
            navAdmin: "Administration",
            navUsers: "Users",
            navAudit: "Audit log",
            navStats: "Analytics",
            gradeTitle: "Grade one lab report",
            gradeSub: "Paste the report text and the student's code. Every deduction is traced back to a paragraph or a code line.",
            reportLabel: "Report text",
            codeLabel: "Student code (Python)",
            titleLabel: "Submission title",
            titlePlaceholder: "e.g. Measuring g with a pendulum",
            reportPlaceholder: "Paste the full report: Purpose / Method / Results / Discussion / Conclusion",
            codePlaceholder: "def analyse(data): ...",
            grade: "Grade submission",
            grading: "Grading…",
            clear: "Clear",
            loadDemo: "Load demo",
            demoLoaded: "Demo report loaded",
            privacy: "All grading runs locally — no cloud model, no network.",
            emptyResult: "No grade yet",
            emptyHint: "Fill in the report (or load the demo) and press Grade. The rubric, evidence and suggestions will appear here.",
            step1: "Paste report + code",
            step2: "Read scores and evidence",
            step3: "Apply the suggestions",
            totalScore: "Total score",
            rawScore: "Rule score",
            calibrated: "Calibrated",
            gradeLabel: "Grade",
            coverage: "Section coverage",
            missing: "Missing sections",
            similarity: "Max similarity",
            dimensions: "Rubric dimensions",
            evidence: "Evidence",
            comment: "Comment",
            codeMetrics: "Code static analysis",
            issues: "Detected patterns",
            codeQuality: "Code quality",
            suggestions: "Personalised suggestions",
            impact: "Impact",
            where: "Where",
            calibration: "Calibration model",
            calibrationNote: "Linear regression trained on the 20 built-in graded samples (features: five rule scores → teacher total).",
            treeRules: "Grade decision tree",
            treeNote: "ID3 tree trained on calibrated score, section coverage and code quality; rules below explain the assigned grade.",
            treeGrade: "Tree grade",
            thresholdGrade: "Threshold grade",
            guardNote: "The final grade is the more conservative of the two.",
            exportJson: "Export JSON",
            copySummary: "Copy summary",
            summary: "Summary",
            sectionsFound: "Sections detected",
            chars: "characters",
            sentences: "sentences",
            batchTitle: "Batch grading",
            batchSub: "Paste a JSON array of submissions, or load the demo batch. Up to 30 reports per run.",
            batchInput: "Batch JSON",
            batchFormat: 'Format: [{"title": "...", "report": "...", "code": "..."}]',
            runBatch: "Grade all",
            running: "Grading…",
            batchDemo: "Load demo batch",
            batchResults: "Results",
            batchEmpty: "No batch yet",
            batchEmptyHint: "Paste JSON above and press Grade all.",
            average: "Average",
            highest: "Highest",
            lowest: "Lowest",
            distribution: "Grade distribution",
            report: "Report",
            score: "Score",
            gradeShort: "Grade",
            rank: "#",
            index: "index",
            rubricTitle: "Rubric editor",
            rubricSub: "Adjust the weight of each dimension. Weights are normalised to 100% before saving.",
            weight: "Weight",
            saveRubric: "Save rubric",
            resetRubric: "Restore defaults",
            rubricSaved: "Rubric saved",
            rubricReadOnly: "Only administrators can change the rubric; you can inspect it here.",
            sumLabel: "Sum",
            samplesCount: "Graded samples",
            sampleAverage: "Sample average",
            r2Label: "R²",
            samplesTitle: "Built-in graded samples",
            samplesSub: "Twenty reports scored by a teacher. They serve as the TF-IDF corpus and the supervised training set.",
            quality: "Quality",
            humanTotal: "Teacher total",
            humanScores: "Teacher dimensions",
            historyTitle: "History",
            historySub: "Your grading runs are stored locally for this account.",
            singleRuns: "Single gradings",
            batchRuns: "Batch runs",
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
            userRole: "Teacher",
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
            authTitle: "A grader that shows its evidence.",
            authSub: "Static analysis of the code, structural parsing of the report, a five-dimension rubric, and a linear calibration learned from 20 teacher-scored samples.",
            authPoint1: "Five-dimension rubric with paragraph-level evidence",
            authPoint2: "AST-based code review instead of keyword counting",
            authPoint3: "Decision tree grade with readable rules",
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
            guestNote: "Sign in to save your grading history",
            methodTitle: "AI methods used",
            about: "About this build",
            createdAt: "Created",
            required: "This field is required",
            tooLong: "Too long",
            notAdmin: "Administrator privileges required",
            noSamples: "No samples loaded",
            loading: "Loading…",
            saved: "Saved",
            cancelled: "Cancelled",
            gradeA: "A — Excellent",
            gradeB: "B — Good",
            gradeC: "C — Fair",
            gradeD: "D — Weak",
            gradeF: "F — Insufficient",
            allSections: "All five sections present",
            noIssues: "No code pattern issues detected",
            whoEdits: "Weights are normalised automatically",
        },
        zh: {                                                                        // 中文
            cancel: "取消",
            navGrade: "单份批改",
            navBatch: "批量批改",
            navRubric: "评分量规",
            navSamples: "已评分样本",
            navHistory: "历史记录",
            navSettings: "设置",
            navAdmin: "管理",
            navUsers: "用户管理",
            navAudit: "审计日志",
            navStats: "数据统计",
            gradeTitle: "单份实验报告批改",
            gradeSub: "粘贴报告正文与学生代码，每个扣分点都能追溯到具体段落或代码行。",
            reportLabel: "报告正文",
            codeLabel: "学生代码（Python）",
            titleLabel: "提交标题",
            titlePlaceholder: "例如：单摆测量重力加速度",
            reportPlaceholder: "粘贴完整报告：目的 / 方法 / 结果 / 讨论 / 结论",
            codePlaceholder: "def analyse(data): ...",
            grade: "开始批改",
            grading: "批改中…",
            clear: "清空",
            loadDemo: "载入演示",
            demoLoaded: "演示报告已载入",
            privacy: "全部在本机计算，不调用云端模型，不联网。",
            emptyResult: "还没有批改结果",
            emptyHint: "填写报告（或载入演示），点击“开始批改”，这里会显示量规得分、证据与改进建议。",
            step1: "粘贴报告与代码",
            step2: "看得分与证据",
            step3: "按建议修改",
            totalScore: "总分",
            rawScore: "规则分",
            calibrated: "校准后",
            gradeLabel: "等级",
            coverage: "章节覆盖率",
            missing: "缺失章节",
            similarity: "最高相似度",
            dimensions: "量规维度",
            evidence: "证据",
            comment: "评语",
            codeMetrics: "代码静态分析",
            issues: "识别到的模式",
            codeQuality: "代码质量",
            suggestions: "个性化改进建议",
            impact: "影响分",
            where: "位置",
            calibration: "校准模型",
            calibrationNote: "用 20 份内置已评分样本训练的线性回归（特征：五维规则分 → 教师总分）。",
            treeRules: "等级决策树",
            treeNote: "在“校准分 / 章节覆盖率 / 代码质量”上训练的 ID3 决策树，下列规则解释了等级是怎么判出来的。",
            treeGrade: "决策树判断",
            thresholdGrade: "阈值判断",
            guardNote: "最终等级取两者中更保守的一档。",
            exportJson: "导出 JSON",
            copySummary: "复制摘要",
            summary: "摘要",
            sectionsFound: "识别到的章节",
            chars: "字符",
            sentences: "句",
            batchTitle: "批量批改",
            batchSub: "粘贴 JSON 数组或载入演示批次，一次最多 30 份。",
            batchInput: "批量 JSON",
            batchFormat: "格式：[{\"title\": \"...\", \"report\": \"...\", \"code\": \"...\"}]",
            runBatch: "全部批改",
            running: "批改中…",
            batchDemo: "载入演示批次",
            batchResults: "批改结果",
            batchEmpty: "还没有批量结果",
            batchEmptyHint: "在上面粘贴 JSON，然后点击“全部批改”。",
            average: "平均分",
            highest: "最高分",
            lowest: "最低分",
            distribution: "等级分布",
            report: "报告",
            score: "得分",
            gradeShort: "等级",
            rank: "序号",
            index: "下标",
            rubricTitle: "评分量规编辑器",
            rubricSub: "调整各维度权重，保存前会自动归一化到 100%。",
            weight: "权重",
            saveRubric: "保存量规",
            resetRubric: "恢复默认",
            rubricSaved: "量规已保存",
            rubricReadOnly: "只有管理员可以修改量规，这里可以查看当前配置。",
            sumLabel: "合计",
            samplesCount: "已评分样本",
            sampleAverage: "样本平均分",
            r2Label: "R²",
            samplesTitle: "内置已评分样本",
            samplesSub: "20 份由教师打分的报告，同时作为 TF-IDF 语料与监督学习训练集。",
            quality: "质量档位",
            humanTotal: "教师总分",
            humanScores: "教师五维分",
            historyTitle: "历史记录",
            historySub: "本账号下的批改记录保存在本地数据库。",
            singleRuns: "单份批改",
            batchRuns: "批量批改",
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
            userRole: "教师",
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
            authTitle: "一个把证据摆出来的批改系统。",
            authSub: "代码静态分析 + 报告结构解析 + 五维量规，并用 20 份教师已评分样本训练线性校准模型。",
            authPoint1: "五维量规，每个扣分都有段落级证据",
            authPoint2: "基于 AST 的代码审查，而不是关键词计数",
            authPoint3: "决策树给等级，并给出可读规则",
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
            guestNote: "登录后可保存批改历史",
            methodTitle: "用到的 AI 方法",
            about: "关于本应用",
            createdAt: "创建于",
            required: "此项必填",
            tooLong: "内容过长",
            notAdmin: "需要管理员权限",
            noSamples: "样本尚未加载",
            loading: "加载中…",
            saved: "已保存",
            cancelled: "已取消",
            gradeA: "A — 优秀",
            gradeB: "B — 良好",
            gradeC: "C — 中等",
            gradeD: "D — 及格边缘",
            gradeF: "F — 不及格",
            allSections: "五个章节齐全",
            noIssues: "未发现代码模式问题",
            whoEdits: "权重会自动归一化",
        },
    };                                                                             // 字典结束

    // ---------------------------------------------------------------- 演示数据
    // 演示报告刻意与后端样本库话题不同（摩擦系数），避免“与样本雷同”的演示误会。
    const DEMO_REPORT = [                                                          // 演示报告：用数组拼段落，便于阅读
        "Purpose",                                                                   // 章节标题
        "The aim of this experiment is to determine the kinetic friction coefficient between a wooden block and a steel track, and to check whether the coefficient depends on the block mass.",  // 目的
        "",                                                                          // 空行
        "Method",                                                                    // 章节标题
        "A 200 g wooden block was pulled along a 1.50 m steel track by a spring scale at a constant speed. Four additional masses of 100 g were added one by one, and the pulling force was read three times for each configuration. The normal force was computed as Fn = m * 9.81.",  // 方法
        "",                                                                          // 空行
        "Results",                                                                   // 章节标题
        "The pulling force increased from 0.78 N at 0.20 kg to 1.95 N at 0.60 kg. A linear fit of friction force against normal force gave a slope of 0.332, so the kinetic friction coefficient is 0.332 with a relative error of 1.8% compared with the manual value of 0.326.",  // 结果
        "",                                                                          // 空行
        "Discussion",                                                                // 章节标题
        "The friction force is proportional to the normal force, which confirms Amontons' law because the ratio stays constant across all five masses. The small deviation of 1.8% is probably caused by surface contamination and by the difficulty of keeping the block at exactly constant speed, so the reading fluctuates by about 0.05 N.",  // 讨论
        "",                                                                          // 空行
        "Conclusion",                                                                // 章节标题
        "The kinetic friction coefficient is 0.332 and it does not depend on mass within the tested range. Cleaning the track and using a motorised puller would reduce the random error next time.",  // 结论
    ].join("\n");                                                                  // 合并为纯文本

    // 演示代码：带文档字符串与注释，静态分析会给出较高代码质量。
    const DEMO_CODE = [
        "# Estimate the kinetic friction coefficient from force data",              // 注释
        "def friction_coefficient(normal_forces, friction_forces):",                // 函数定义
        '    """Return the slope of F_friction against F_normal."""',               // 文档字符串
        "    n = len(normal_forces)",                                               // 样本数
        "    mean_x = sum(normal_forces) / n",                                      // x 均值
        "    mean_y = sum(friction_forces) / n",                                    // y 均值
        "    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(normal_forces, friction_forces))",  // 协方差分子
        "    den = sum((x - mean_x) ** 2 for x in normal_forces)",                   // 方差分母
        "    return num / den",                                                     // 返回斜率
        "",                                                                         // 空行
        "print(friction_coefficient([1.96, 2.94, 3.92, 4.91, 5.89], [0.78, 1.17, 1.36, 1.62, 1.95]))",  // 调用
    ].join("\n");                                                                 // 合并为代码文本

    // 批量演示：两条不同质量的提交（第二条故意缺章节、代码裸 except）。
    const DEMO_BATCH = [                                                          // 批次数组
        {
            title: "Friction coefficient (complete)",                                 // 标题
            report: DEMO_REPORT,                                                      // 完整报告
            code: DEMO_CODE,                                                          // 规范代码
        },
        {
            title: "Friction coefficient (incomplete)",                               // 标题
            report: "Purpose\nMeasure friction.\n\nMethod\nWe pulled the block and wrote down numbers.\n\nResults\nThe force increased a lot as we added mass.",  // 缺讨论与结论
            code: "try:\n    value = eval(input('mass'))\n    print(value)\nexcept:\n    pass\n",  // 裸 except + eval
        },
    ];                                                                            // 批次结束

    // ------------------------------------------------------------------- 应用
    const app = createApp({                                                       // 创建应用
        setup() {                                                                   // 组合式 API 入口
            // ---------------- 基础状态
            const meta = ref({
                name_en: "Lab Report Grader",
                name_zh: "智能实验报告批改系统",
                tagline_en: "",
                tagline_zh: "",
                methods: [],
                port: 17835,
                version: "1.0.0",
                accent: "#0ea5e9",
                accent2: "#8b5cf6"
            });  // 元信息默认值
            const lang = ref(UI.getLang("en"));                                        // 语言偏好（默认英文）
            const theme = ref(UI.getTheme());                                          // 主题偏好
            const user = ref(null);                                                    // 当前用户
            const page = ref("grade");                                                 // 当前页面
            const authMode = ref("login");                                             // 登录 / 注册
            const authForm = reactive({username: "", password: "", display_name: ""}); // 认证表单
            const authBusy = ref(false);                                               // 认证请求中

            // ---------------- 单份批改状态
            const form = reactive({title: "", report: "", code: ""});                 // 批改表单
            const result = ref(null);                                                  // 批改结果
            const busy = ref(false);                                                   // 批改中
            const formError = ref("");                                                 // 表单校验错误

            // ---------------- 批量批改状态
            const batchText = ref("");                                                 // 批量 JSON 文本
            const batchResult = ref(null);                                             // 批量结果
            const batchBusy = ref(false);                                              // 批量中
            const batchError = ref("");                                                // 批量错误

            // ---------------- 量规 / 样本状态
            const rubric = reactive({
                weights: {},
                default: {},
                dimensions: [],
                samples: 0,
                sample_average: 0,
                calibration_r2: 0,
                can_edit: false
            });  // 量规
            const rubricBusy = ref(false);                                             // 保存中
            const samples = ref([]);                                                   // 样本列表
            const samplesR2 = ref(0);                                                  // 样本校准 R²

            // ---------------- 历史 / 管理状态
            const history = ref([]);                                                   // 历史记录
            const users = ref([]);                                                     // 用户列表
            const userStats = ref({});                                                 // 用户统计
            const audit = ref([]);                                                     // 审计
            const stats = ref(null);                                                   // 统计面板
            const pwdForm = reactive({old_password: "", new_password: ""});           // 改密表单
            const feedback = reactive({rating: 5, comment: ""});                      // 反馈表单

            // ---------------- 计算属性
            const t = function (key) {                                                  // 翻译函数
                return (T[lang.value] && T[lang.value][key]) || T.en[key] || key;          // 回退英文
            };
            const localText = function (en, zh) {                                       // 双语二选一
                return lang.value === "zh" ? zh : en;                                    // 按语言返回
            };
            const isAdmin = computed(function () {                                      // 是否管理员
                return !!user.value && user.value.role === "admin";                        // 布尔
            });
            const weightSum = computed(function () {                                    // 当前权重之和
                return Object.keys(rubric.weights).reduce(function (acc, key) {           // 逐项累加
                    return acc + Number(rubric.weights[key] || 0);                          // 转数字
                }, 0);                                                                    // 初值 0
            });
            const gradeColor = computed(function () {                                   // 分数环颜色
                if (!result.value) {
                    return "var(--accent)";
                }                            // 无结果
                const s = result.value.score;                                             // 总分
                return s >= 85 ? "var(--ok)" : (s >= 70 ? "var(--warn)" : "var(--danger)"); // 三档
            });
            const dimensionRows = computed(function () {                                // 维度条数据
                if (!result.value) {
                    return [];
                }                                         // 无结果
                return result.value.dimensions.map(function (d) {                          // 映射成视图模型
                    return {
                        key: d.key,                                                            // id
                        name: lang.value === "zh" ? d.name_zh : d.name_en,                     // 名称
                        score: d.score,                                                        // 0~100
                        weight: Math.round(d.weight * 100),                                    // 权重百分比
                        weighted: d.weighted,                                                  // 加权分
                        comment: lang.value === "zh" ? d.comment_zh : d.comment_en,            // 评语
                        evidence: d.evidence || [],                                            // 证据
                        color: d.score >= 85 ? "var(--ok)" : (d.score >= 70 ? "var(--warn)" : "var(--danger)"),  // 颜色
                    };
                });
            });
            const historySingle = computed(function () {                                // 单份历史
                return history.value.filter(function (h) {
                    return h.kind === "report_grade";
                });  // 过滤
            });
            const historyBatch = computed(function () {                                 // 批量历史
                return history.value.filter(function (h) {
                    return h.kind === "report_batch";
                });  // 过滤
            });
            const pageTitle = computed(function () {                                    // 顶栏标题
                const map = {
                    grade: "gradeTitle",
                    batch: "batchTitle",
                    rubric: "rubricTitle",
                    samples: "samplesTitle",
                    history: "historyTitle",
                    settings: "settingsTitle",
                    users: "adminUsers",
                    audit: "adminAudit",
                    stats: "adminStats",
                };                                                                        // 页面 -> 文案键
                return t(map[page.value] || "gradeTitle");                                // 返回翻译
            });
            const navGroups = computed(function () {                                    // 侧边导航结构
                const groups = [                                                          // 第一个分组：工作区
                    {
                        label: t("navGrade"),                                                 // 分组名（复用作“工作区”标签）
                        items: [
                            {id: "grade", icon: "✎", key: "navGrade"},                          // 单份批改
                            {id: "batch", icon: "▤", key: "navBatch"},                          // 批量批改
                            {id: "rubric", icon: "⚖", key: "navRubric"},                        // 量规
                            {id: "samples", icon: "◫", key: "navSamples"},                      // 样本
                            {id: "history", icon: "◷", key: "navHistory"},                      // 历史
                        ],
                    },
                ];                                                                        // 分组结束
                if (isAdmin.value) {                                                      // 管理员追加
                    groups.push({
                        label: t("navAdmin"),                                                 // 分组名
                        items: [
                            {id: "users", icon: "☷", key: "navUsers"},                          // 用户
                            {id: "audit", icon: "☰", key: "navAudit"},                          // 审计
                            {id: "stats", icon: "◔", key: "navStats"},                          // 统计
                        ],
                    });
                }
                groups.push({label: t("navSettings"), items: [{id: "settings", icon: "⚙", key: "navSettings"}]});  // 设置单独一组
                return groups;                                                            // 返回
            });

            // ---------------- 通用方法
            function toggleLang() {                                                     // 切换语言
                lang.value = lang.value === "en" ? "zh" : "en";                           // 取反
                UI.setLang(lang.value);                                                   // 记住选择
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
                }                               // 历史需刷新
                if (target === "rubric") {
                    loadRubric();
                }                                 // 量规需刷新
                if (target === "samples") {
                    loadSamples();
                }                               // 样本需刷新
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
            function gradeName(code) {                                                   // 等级显示名
                const map = {A: "gradeA", B: "gradeB", C: "gradeC", D: "gradeD", F: "gradeF"};  // 映射
                return t(map[code] || "gradeF");                                          // 返回翻译
            }

            function sectionName(key) {                                                  // 章节显示名
                const map = {                                                             // 章节键 -> 双语
                    purpose: {en: "Purpose", zh: "目的"}, method: {en: "Method", zh: "方法"},
                    results: {en: "Results", zh: "结果"}, discussion: {en: "Discussion", zh: "讨论"},
                    conclusion: {en: "Conclusion", zh: "结论"}, preamble: {en: "Opening", zh: "开篇"},
                };                                                                        // 映射结束
                const item = map[key] || {en: key, zh: key};                             // 兜底
                return lang.value === "zh" ? item.zh : item.en;                            // 按语言返回
            }

            // ---------------- 认证
            async function submitAuth() {                                               // 登录 / 注册
                formError.value = "";                                                     // 清除错误
                if (!authForm.username.trim()) {                                         // 用户名校验
                    UI.toast(t("required"), "warn");                                        // 提示
                    return;                                                                // 结束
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
                    UI.setToken(data.token);                                                // 保存令牌
                    await afterLogin(data.user);                                            // 初始化
                    UI.toast(t("welcomeBack"), "ok");                                       // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误提示
                } finally {
                    authBusy.value = false;                                                 // 解除忙碌
                }
            }

            async function afterLogin(userData) {                                       // 登录后初始化
                user.value = userData;                                                    // 保存用户
                page.value = "grade";                                                     // 回到主功能
                await Promise.all([loadRubric(), loadSamples()]);                         // 并行加载量规与样本
            }

            async function logout() {                                                   // 退出
                try {
                    await UI.post("/api/auth/logout", {});
                } catch (e) { /* 忽略网络错误 */
                }
                UI.setToken("");                                                          // 清令牌
                user.value = null;                                                        // 清用户
                page.value = "grade";                                                     // 回主功能
            }

            function handleUnauthorized() {                                             // 401 回调
                user.value = null;                                                        // 回登录页
                UI.toast(t("pleaseWait"), "warn");                                        // 温和提示
            }

            // ---------------- 单份批改
            function loadDemo() {                                                       // 载入演示
                form.title = "Kinetic friction coefficient";                             // 标题
                form.report = DEMO_REPORT;                                                // 报告
                form.code = DEMO_CODE;                                                    // 代码
                result.value = null;                                                      // 清旧结果
                UI.toast(t("demoLoaded"), "ok");                                          // 提示
            }

            function clearForm() {                                                      // 清空表单
                form.title = "";                                                          // 标题
                form.report = "";                                                         // 报告
                form.code = "";                                                           // 代码
                result.value = null;                                                      // 结果
                formError.value = "";                                                     // 错误
            }

            async function runGrade() {                                                 // 执行批改
                formError.value = "";                                                     // 清错误
                if (form.report.trim().length < 20) {                                     // 报告太短
                    formError.value = t("required");                                        // 就地提示
                    UI.toast(t("required"), "warn");                                        // 轻提示
                    return;                                                                // 结束
                }
                busy.value = true;                                                        // 忙碌
                try {
                    result.value = await UI.post("/api/engine/grade", {                      // 请求
                        title: form.title,                                                     // 标题
                        report: form.report,                                                   // 报告
                        code: form.code,                                                       // 代码
                    });
                    UI.toast(t("saved"), "ok");                                             // 保存提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    busy.value = false;                                                     // 解除忙碌
                }
            }

            function exportResult() {                                                   // 导出 JSON
                if (!result.value) {
                    return;
                }                                             // 无结果
                UI.download("grading-report.json", JSON.stringify(result.value, null, 2), "application/json");  // 下载
            }

            function copySummary() {                                                    // 复制摘要
                if (!result.value) {
                    return;
                }                                             // 无结果
                const text = lang.value === "zh" ? result.value.summary_zh : result.value.summary_en;  // 摘要
                UI.copy(text);                                                            // 复制
            }

            // ---------------- 批量批改
            function loadDemoBatch() {                                                  // 载入演示批次
                batchText.value = JSON.stringify(DEMO_BATCH, null, 2);                     // 格式化为 JSON
                batchResult.value = null;                                                 // 清结果
                batchError.value = "";                                                    // 清错误
            }

            function batchBars() {                                                       // 等级分布柱状图
                if (!batchResult.value) {
                    return "";
                }                                     // 无结果
                const dist = batchResult.value.stats.distribution;                         // 分布
                const items = Object.keys(dist).map(function (key) {                       // 转成图表数据
                    return {label: key, value: dist[key]};                                 // 等级与数量
                });
                return UI.barChart(items, {width: 620, height: 190});                     // 画 SVG
            }

            async function runBatch() {                                                 // 执行批量
                batchError.value = "";                                                    // 清错误
                let items;                                                                // 解析结果
                try {
                    items = JSON.parse(batchText.value || "[]");                             // 解析 JSON
                } catch (e) {
                    batchError.value = "JSON parse error: " + e.message;                     // 解析失败
                    return;                                                                // 结束
                }
                if (!Array.isArray(items) || !items.length) {                             // 必须是数组
                    batchError.value = t("batchFormat");                                    // 提示格式
                    return;                                                                // 结束
                }
                batchBusy.value = true;                                                   // 忙碌
                try {
                    batchResult.value = await UI.post("/api/engine/batch", {items: items}); // 请求
                    UI.toast(t("saved"), "ok");                                             // 提示
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    batchBusy.value = false;                                                // 解除忙碌
                }
            }

            // ---------------- 量规
            async function loadRubric() {                                               // 拉取量规
                try {
                    const data = await UI.get("/api/engine/rubric");                        // 请求
                    rubric.weights = data.weights;                                          // 权重
                    rubric.default = data.default;                                          // 默认值
                    rubric.dimensions = data.dimensions;                                    // 维度定义
                    rubric.samples = data.samples;                                          // 样本数
                    rubric.sample_average = data.sample_average;                             // 样本均值
                    rubric.calibration_r2 = data.calibration_r2;                             // R²
                    rubric.can_edit = data.can_edit;                                         // 编辑权限
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            function resetRubric() {                                                    // 恢复默认权重
                Object.keys(rubric.default).forEach(function (key) {                       // 遍历默认值
                    rubric.weights[key] = rubric.default[key];                              // 覆盖
                });
                UI.toast(t("resetRubric"), "ok");                                         // 提示
            }

            async function saveRubric() {                                               // 保存量规
                rubricBusy.value = true;                                                  // 忙碌
                try {
                    const data = await UI.post("/api/engine/rubric", {weights: rubric.weights});  // 请求
                    rubric.weights = data.weights;                                          // 用归一化后的值刷新
                    UI.toast(t("rubricSaved"), "ok");                                        // 提示
                    if (result.value) {
                        await runGrade();
                    }                                  // 已有结果时立即重算
                } catch (e) {
                    UI.toast(e.message, "error");                                           // 错误
                } finally {
                    rubricBusy.value = false;                                               // 解除忙碌
                }
            }

            // ---------------- 样本
            async function loadSamples() {                                              // 拉取样本
                try {
                    const data = await UI.get("/api/engine/samples");                       // 请求
                    samples.value = data.samples;                                           // 样本
                    samplesR2.value = data.calibration_r2;                                   // R²
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            // ---------------- 历史
            async function loadHistory() {                                              // 加载历史
                try {
                    history.value = await UI.get("/api/records");                           // 全部记录
                    history.value = history.value.filter(function (r) {                      // 只保留本项目两种类型
                        return r.kind === "report_grade" || r.kind === "report_batch";          // 过滤条件
                    });
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function deleteRecord(item) {                                          // 删除记录
                const ok = await UI.confirm(t("delete"), "#" + item.id + "?");             // 确认
                if (!ok) {
                    return;
                }                                                       // 取消
                try {
                    await UI.del("/api/records/" + item.id);                                 // 删除
                    history.value = history.value.filter(function (r) {
                        return r.id !== item.id;
                    });  // 本地移除
                    UI.toast(t("deleted"), "ok");                                            // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            // ---------------- 设置
            async function updatePassword() {                                            // 修改密码
                if (pwdForm.new_password.length < 6) {                                     // 长度校验
                    UI.toast(t("newPassword"), "warn");                                      // 提示
                    return;                                                                 // 结束
                }
                try {
                    const data = await UI.post("/api/auth/password", pwdForm);                // 请求
                    UI.setToken(data.token);                                                 // 更新令牌
                    pwdForm.old_password = "";                                               // 清表单
                    pwdForm.new_password = "";                                               // 清表单
                    UI.toast(t("passwordUpdated"), "ok");                                     // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function submitFeedback() {                                            // 提交反馈
                try {
                    await UI.post("/api/feedback", {rating: feedback.rating, comment: feedback.comment});  // 请求
                    feedback.comment = "";                                                   // 清空
                    UI.toast(t("feedbackThanks"), "ok");                                      // 提示
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            // ---------------- 管理端
            async function loadUsers() {                                                 // 用户列表
                try {
                    const data = await UI.get("/api/admin/users");                           // 请求
                    users.value = data.users;                                                // 用户
                    userStats.value = data.stats;                                            // 统计
                } catch (e) {
                    UI.toast(e.message, "error");
                }                               // 错误
            }

            async function createUser() {                                                // 新建用户
                const payload = {username: "", password: "", display_name: "", role: "user"};  // 暂存
                const id = await UI.modal({                                                // 弹窗
                    title: t("createUser"),                                                  // 标题
                    html: '<div class="field"><label class="label">' + t("username") + '</label><input class="input" id="cu-name" /></div>' +
                        '<div class="field"><label class="label">' + t("password") + '</label><input class="input" id="cu-pass" type="password" /></div>' +
                        '<div class="field"><label class="label">' + t("displayName") + '</label><input class="input" id="cu-display" /></div>' +
                        '<div class="field"><label class="label">' + t("role") + '</label><select class="select" id="cu-role"><option value="user">' + t("userRole") + '</option><option value="admin">' + t("adminRole") + '</option></select></div>',  // 表单
                    actions: [
                        {id: "cancel", label: t("cancel"), kind: "ghost"},                    // 取消
                        {
                            id: "ok", label: t("createUser"), kind: "primary",                   // 确认
                            onClick: function (box) {                                            // 读取输入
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
                }                              // 错误
            }

            async function toggleActive(u) {                                             // 启用 / 停用
                try {
                    await UI.patch("/api/admin/users/" + u.id, {active: !u.active});        // 请求
                    await loadUsers();                                                       // 刷新
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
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
                }                              // 错误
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
                }                              // 错误
            }

            async function loadAudit() {                                                 // 审计
                try {
                    audit.value = await UI.get("/api/admin/audit?limit=300");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            async function exportAudit() {                                               // 导出审计 CSV
                try {
                    const resp = await fetch("/api/admin/audit.csv", {                       // 带令牌请求
                        headers: {Authorization: "Bearer " + UI.getToken()},                 // 鉴权头
                    });
                    const blob = await resp.blob();                                          // 二进制
                    const url = URL.createObjectURL(blob);                                   // 临时地址
                    const a = document.createElement("a");                                   // 链接
                    a.href = url;                                                            // 地址
                    a.download = "audit.csv";                                                // 文件名
                    a.click();                                                               // 触发下载
                    URL.revokeObjectURL(url);                                                // 释放
                } catch (e) {
                    UI.toast(e.message, "error");
                }                              // 错误
            }

            async function loadStats() {                                                 // 统计
                try {
                    stats.value = await UI.get("/api/admin/stats");
                } catch (e) {
                    UI.toast(e.message, "error");
                }
            }

            function actionBars() {                                                      // 动作分布图
                if (!stats.value) {
                    return "";
                }                                           // 无数据
                const items = (stats.value.audit.actions || []).map(function (a) {          // 转换
                    return {label: a.action, value: a.c};                                  // 标签与数值
                });
                return UI.barChart(items, {width: 640, height: 230});                     // 画图
            }

            // ---------------- 初始化
            onMounted(async function () {                                                // 挂载后执行
                UI.onUnauthorized = handleUnauthorized;                                    // 注册 401 回调
                UI.setTheme(theme.value);                                                  // 应用主题
                document.documentElement.setAttribute("lang", lang.value);                  // 设置语言
                try {
                    const m = await UI.get("/api/meta");                                     // 元信息
                    meta.value = m;                                                          // 保存
                    document.title = localText(m.name_en, m.name_zh);                        // 标题
                    document.documentElement.style.setProperty("--accent", m.accent || "#0ea5e9");  // 主色
                    document.documentElement.style.setProperty("--accent-2", m.accent2 || "#8b5cf6");  // 辅助色
                    document.documentElement.style.setProperty("--accent-soft", hexToSoft(m.accent));  // 淡底
                } catch (e) { /* 元信息失败不阻塞 */
                }
                if (UI.getToken()) {                                                       // 有令牌
                    try {
                        const me = await UI.get("/api/auth/me");                               // 校验会话
                        await afterLogin(me.user);                                             // 初始化
                    } catch (e) {
                        UI.setToken("");
                    }                                         // 失效则清掉
                }
            });

            function hexToSoft(hex) {                                                    // 十六进制转淡底
                const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");                            // 匹配
                if (!m) {
                    return "rgba(14,165,233,0.14)";
                }                                // 默认
                const n = parseInt(m[1], 16);                                              // 转数字
                const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;                // 三通道
                return "rgba(" + r + "," + g + "," + b + ",0.14)";                         // 返回
            }

            // ---------------- 暴露给模板
            return {
                UI, t, lang, theme, meta, user, page, authMode, authForm, authBusy,        // 基础
                form, result, busy, formError,                                             // 单份批改
                batchText, batchResult, batchBusy, batchError,                             // 批量
                rubric, rubricBusy, samples, samplesR2, weightSum,                         // 量规 / 样本
                history, historySingle, historyBatch, users, userStats, audit, stats,       // 历史 / 管理
                pwdForm, feedback, navGroups, pageTitle, isAdmin, gradeColor,               // 计算属性
                dimensionRows, localText, toggleLang, toggleTheme, go, initials,            // 工具
                gradeName, sectionName, submitAuth, logout, loadDemo, clearForm, runGrade,  // 方法
                exportResult, copySummary, loadDemoBatch, batchBars, runBatch, loadRubric, // 方法
                resetRubric, saveRubric, loadSamples, loadHistory, deleteRecord,            // 方法
                updatePassword, submitFeedback, loadUsers, createUser, toggleActive,        // 管理
                resetUserPassword, deleteUser, loadAudit, exportAudit, loadStats, actionBars, // 管理
                demoCount: DEMO_BATCH.length,                                              // 演示批次数量
            };                                                                           // 返回结束
        },

        // ------------------------------------------------------------------ 模板
        template: `
<div class="auth" v-if="!user">
  <div class="auth-art">
    <div class="brand" style="padding:0">
      <div class="brand-mark">RG</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Introduction to AI · Practice 05</div>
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
      <div class="brand-mark">RG</div>
      <div>
        <div class="brand-name">{{ localText(meta.name_en, meta.name_zh) }}</div>
        <div class="brand-sub">Practice 05 · Rubric grader</div>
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
      <!-- ================= 单份批改 ================= -->
      <section v-if="page === 'grade'" class="fade-in">
        <div class="page-head"><h2>{{ t('gradeTitle') }}</h2><p>{{ t('gradeSub') }}</p></div>
        <div class="grade-grid">
          <div class="card">
            <div class="card-head">
              <div class="card-title">{{ t('reportLabel') }}</div>
              <div class="spacer"></div>
              <button class="btn sm ghost" @click="loadDemo">{{ t('loadDemo') }}</button>
            </div>
            <div class="field">
              <label class="label">{{ t('titleLabel') }}</label>
              <input class="input" v-model="form.title" :placeholder="t('titlePlaceholder')" />
            </div>
            <div class="field">
              <textarea class="editor tall" v-model="form.report" :placeholder="t('reportPlaceholder')"></textarea>
              <div class="editor-foot"><span>{{ form.report.length }} {{ t('chars') }}</span></div>
              <div class="hint danger-text" v-if="formError">{{ formError }}</div>
            </div>
            <div class="field">
              <label class="label">{{ t('codeLabel') }}</label>
              <textarea class="editor" v-model="form.code" spellcheck="false" :placeholder="t('codePlaceholder')"></textarea>
            </div>
            <div class="row wrap">
              <button class="btn primary" @click="runGrade" :disabled="busy">{{ busy ? t('grading') : t('grade') }}</button>
              <button class="btn ghost" @click="clearForm">{{ t('clear') }}</button>
              <span class="faint small">{{ t('privacy') }}</span>
            </div>
          </div>

          <div class="card result-col">
            <div class="empty" v-if="!result">
              <div class="big">✎</div>
              <div class="bold">{{ t('emptyResult') }}</div>
              <div class="small">{{ t('emptyHint') }}</div>
              <div class="col mt-16" style="width:100%;max-width:320px;text-align:left">
                <div class="row small"><span class="chip accent">1</span>{{ t('step1') }}</div>
                <div class="row small"><span class="chip accent">2</span>{{ t('step2') }}</div>
                <div class="row small"><span class="chip accent">3</span>{{ t('step3') }}</div>
              </div>
            </div>
            <div v-else class="fade-in">
              <div class="result-head">
                <div class="ring" v-html="UI.donut(result.score / 100, { size: 108, stroke: 10, color: gradeColor })"></div>
                <div class="summary">
                  <div class="row">
                    <span class="grade-badge" :class="'g' + result.grade">{{ result.grade }}</span>
                    <span class="small muted">{{ gradeName(result.grade) }}</span>
                  </div>
                  <h3 class="mt-8">{{ lang === 'zh' ? result.summary_zh : result.summary_en }}</h3>
                  <div class="score-meta mt-8">
                    <span class="chip">{{ t('rawScore') }} {{ result.score_raw }}</span>
                    <span class="chip accent">{{ t('calibrated') }} {{ result.score }}</span>
                    <span class="chip" :class="result.coverage >= 1 ? 'ok' : 'warn'">{{ t('coverage') }} {{ Math.round(result.coverage * 100) }}%</span>
                    <span class="chip" :class="result.similarity.max >= 0.9 ? 'danger' : (result.similarity.max >= 0.75 ? 'warn' : '')">{{ t('similarity') }} {{ UI.pct(result.similarity.max, 0) }}</span>
                  </div>
                </div>
              </div>

              <div class="tag-list mt-12" v-if="result.missing && result.missing.length">
                <span class="chip warn" v-for="m in result.missing" :key="m">{{ t('missing') }}: {{ sectionName(m) }}</span>
              </div>
              <div class="tag-list mt-12" v-else>
                <span class="chip ok">{{ t('allSections') }}</span>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('dimensions') }}</div>
              <div class="dim" v-for="d in dimensionRows" :key="d.key">
                <div class="between">
                  <div class="row"><span class="bold small">{{ d.name }}</span><span class="chip">{{ d.weight }}%</span></div>
                  <span class="mono small" :style="{ color: d.color }">{{ d.score }}</span>
                </div>
                <div class="bar mt-8"><i :style="{ width: d.score + '%', background: d.color }"></i></div>
                <div class="small muted mt-8">{{ d.comment }}</div>
                <div class="evidence" v-for="(ev, i) in d.evidence" :key="i">
                  <div class="ev-head">
                    <span class="chip">{{ ev.kind === 'code' ? 'code' : sectionName(ev.where_en.toLowerCase()) || ev.where_en }}</span>
                    <span class="tiny faint" v-if="ev.line">line {{ ev.line }}</span>
                  </div>
                  <div class="ev-quote">{{ ev.quote }}</div>
                </div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('codeMetrics') }}</div>
              <div class="metric-grid">
                <div class="mini-stat"><div class="k">LOC</div><div class="v">{{ result.code.metrics.code_lines }}</div></div>
                <div class="mini-stat"><div class="k">{{ t('codeQuality') }}</div><div class="v">{{ result.code_score }}</div></div>
                <div class="mini-stat"><div class="k">complexity</div><div class="v">{{ result.code.metrics.complexity }}</div></div>
                <div class="mini-stat"><div class="k">functions</div><div class="v">{{ result.code.metrics.functions }}</div></div>
                <div class="mini-stat"><div class="k">comments</div><div class="v">{{ Math.round(result.code.metrics.comment_ratio * 100) }}%</div></div>
                <div class="mini-stat"><div class="k">max line</div><div class="v">{{ result.code.metrics.max_line_length }}</div></div>
              </div>
              <div class="mt-12" v-if="result.code.issues.length">
                <div class="issue" v-for="(it, i) in result.code.issues" :key="i" :class="it.severity">
                  <span class="chip" :class="it.severity === 'high' ? 'danger' : (it.severity === 'medium' ? 'warn' : '')">{{ it.severity }}</span>
                  <div class="small">{{ lang === 'zh' ? it.text_zh : it.text_en }}</div>
                  <span class="tiny faint" v-if="it.line">line {{ it.line }}</span>
                </div>
              </div>
              <div class="small faint mt-8" v-else>{{ t('noIssues') }}</div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('suggestions') }}</div>
              <div class="suggest" v-for="(s, i) in result.suggestions" :key="i">
                <span class="chip" :class="s.severity === 'high' ? 'danger' : (s.severity === 'medium' ? 'warn' : '')">{{ s.impact }}</span>
                <div>
                  <div class="small bold">{{ lang === 'zh' ? s.where_zh : s.where_en }}</div>
                  <div class="small muted">{{ lang === 'zh' ? s.text_zh : s.text_en }}</div>
                </div>
              </div>

              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('calibration') }}</div>
              <div class="small muted">{{ t('calibrationNote') }}</div>
              <div class="row wrap mt-8">
                <span class="chip accent">R² {{ result.calibration.r2 }}</span>
                <span class="chip">{{ result.calibration.samples }} samples</span>
                <span class="chip">b = {{ result.calibration.intercept }}</span>
                <span class="chip" v-for="(w, i) in result.calibration.coefficients" :key="'w'+i">w{{ i + 1 }} {{ w }}</span>
              </div>
              <div class="divider"></div>
              <div class="card-title mb-8">{{ t('treeRules') }}</div>
              <div class="small muted mb-8">{{ t('treeNote') }}</div>
              <div class="row wrap mb-8">
                <span class="chip">{{ t('treeGrade') }}: {{ result.tree_grade }}</span>
                <span class="chip">{{ t('thresholdGrade') }}: {{ result.threshold_grade }}</span>
                <span class="chip accent">{{ t('gradeLabel') }}: {{ result.grade }}</span>
              </div>
              <div class="tiny faint mb-8">{{ t('guardNote') }}</div>
              <div class="code rule-list" v-for="(r, i) in result.tree_rules" :key="i">{{ r }}</div>

              <div class="row mt-16">
                <button class="btn" @click="copySummary">{{ t('copySummary') }}</button>
                <button class="btn ghost" @click="exportResult">{{ t('exportJson') }}</button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 批量批改 ================= -->
      <section v-if="page === 'batch'" class="fade-in">
        <div class="page-head"><h2>{{ t('batchTitle') }}</h2><p>{{ t('batchSub') }}</p></div>
        <div class="card mb-16">
          <div class="card-head">
            <div class="card-title">{{ t('batchInput') }}</div>
            <div class="spacer"></div>
            <button class="btn sm ghost" @click="loadDemoBatch">{{ t('batchDemo') }}</button>
          </div>
          <textarea class="editor mono" style="min-height:200px" v-model="batchText" :placeholder="t('batchFormat')"></textarea>
          <div class="hint mt-8">{{ t('batchFormat') }}</div>
          <div class="hint danger-text" v-if="batchError">{{ batchError }}</div>
          <div class="row mt-12">
            <button class="btn primary" @click="runBatch" :disabled="batchBusy">{{ batchBusy ? t('running') : t('runBatch') }}</button>
            <span class="faint small">{{ t('privacy') }}</span>
          </div>
        </div>

        <div class="card" v-if="batchResult">
          <div class="grid cols-4 mb-16">
            <div class="stat"><div class="k">{{ t('average') }}</div><div class="v">{{ batchResult.stats.average }}</div></div>
            <div class="stat"><div class="k">{{ t('highest') }}</div><div class="v">{{ batchResult.stats.highest }}</div></div>
            <div class="stat"><div class="k">{{ t('lowest') }}</div><div class="v">{{ batchResult.stats.lowest }}</div></div>
            <div class="stat"><div class="k">{{ t('distribution') }}</div><div class="v">{{ Object.keys(batchResult.stats.distribution).length }}</div></div>
          </div>
          <div class="card-title mb-8">{{ t('distribution') }}</div>
          <div v-html="batchBars()"></div>
          <div class="divider"></div>
          <div class="card-title mb-8">{{ t('batchResults') }}</div>
          <table class="table">
            <thead><tr><th>{{ t('rank') }}</th><th>{{ t('report') }}</th><th>{{ t('score') }}</th><th>{{ t('gradeShort') }}</th><th>{{ t('coverage') }}</th></tr></thead>
            <tbody>
              <tr v-for="(r, i) in batchResult.items" :key="i">
                <td class="mono">{{ i + 1 }}</td>
                <td>{{ r.title || '-' }}</td>
                <td class="mono">{{ r.score }}</td>
                <td><span class="chip" :class="r.grade === 'A' || r.grade === 'B' ? 'ok' : (r.grade === 'C' ? 'warn' : 'danger')">{{ r.grade }}</span></td>
                <td class="mono">{{ Math.round((r.coverage || 0) * 100) }}%</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="card" v-else>
          <div class="empty"><div class="big">▤</div><div>{{ t('batchEmpty') }}</div><div class="small">{{ t('batchEmptyHint') }}</div></div>
        </div>
      </section>

      <!-- ================= 量规编辑器 ================= -->
      <section v-if="page === 'rubric'" class="fade-in">
        <div class="page-head"><h2>{{ t('rubricTitle') }}</h2><p>{{ t('rubricSub') }}</p></div>
        <div class="grid side">
          <div class="card">
            <div class="card-title mb-8">{{ t('dimensions') }}</div>
            <div class="rubric-row" v-for="d in rubric.dimensions" :key="d.key">
              <div class="between">
                <div>
                  <div class="bold small">{{ lang === 'zh' ? d.zh : d.en }}</div>
                  <div class="tiny faint">{{ lang === 'zh' ? d.desc_zh : d.desc_en }}</div>
                </div>
                <span class="mono small">{{ Math.round((rubric.weights[d.key] || 0) * 100) }}%</span>
              </div>
              <input class="range mt-8" type="range" min="0" max="60" step="1"
                     :value="Math.round((rubric.weights[d.key] || 0) * 100)"
                     :disabled="!rubric.can_edit"
                     @input="rubric.weights[d.key] = Number($event.target.value) / 100" />
            </div>
            <div class="between mt-12">
              <span class="small muted">{{ t('sumLabel') }}</span>
              <span class="mono">{{ Math.round(weightSum * 100) }}% · {{ t('whoEdits') }}</span>
            </div>
            <div class="row mt-16">
              <button class="btn primary" @click="saveRubric" :disabled="!rubric.can_edit || rubricBusy">{{ rubricBusy ? t('pleaseWait') : t('saveRubric') }}</button>
              <button class="btn ghost" @click="resetRubric">{{ t('resetRubric') }}</button>
            </div>
            <div class="small faint mt-8" v-if="!rubric.can_edit">{{ t('rubricReadOnly') }}</div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('calibration') }}</div>
            <div class="kv">
              <dt>{{ t('samplesCount') }}</dt><dd class="mono">{{ rubric.samples }}</dd>
              <dt>{{ t('sampleAverage') }}</dt><dd class="mono">{{ rubric.sample_average }}</dd>
              <dt>{{ t('r2Label') }}</dt><dd class="mono">{{ rubric.calibration_r2 }}</dd>
              <dt>{{ t('sumLabel') }}</dt><dd class="mono">{{ Math.round(weightSum * 100) }}%</dd>
            </div>
            <div class="divider"></div>
            <div class="small muted">{{ t('calibrationNote') }}</div>
          </div>
        </div>
      </section>

      <!-- ================= 样本库 ================= -->
      <section v-if="page === 'samples'" class="fade-in">
        <div class="page-head"><h2>{{ t('samplesTitle') }}</h2><p>{{ t('samplesSub') }}</p></div>
        <div class="card flush">
          <div class="between" style="padding:14px 16px">
            <div class="card-title">{{ samples.length }} {{ t('samplesCount') }}</div>
            <span class="chip accent">R² {{ samplesR2 }}</span>
          </div>
          <table class="table">
            <thead><tr><th>ID</th><th>{{ t('report') }}</th><th>{{ t('quality') }}</th><th>{{ t('humanTotal') }}</th><th>{{ t('humanScores') }}</th></tr></thead>
            <tbody>
              <tr v-for="s in samples" :key="s.id">
                <td class="mono">{{ s.id }}</td>
                <td>{{ lang === 'zh' ? s.title_zh : s.title_en }}</td>
                <td><span class="chip" :class="s.quality === 'excellent' ? 'ok' : (s.quality === 'weak' ? 'danger' : '')">{{ s.quality }}</span></td>
                <td class="mono bold">{{ s.human_total }}</td>
                <td class="small mono">{{ s.human_scores.correctness }} / {{ s.human_scores.method }} / {{ s.human_scores.analysis }} / {{ s.human_scores.norm }} / {{ s.human_scores.integrity }}</td>
              </tr>
              <tr v-if="!samples.length"><td colspan="5" class="center faint" style="padding:26px">{{ t('noSamples') }}</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- ================= 历史 ================= -->
      <section v-if="page === 'history'" class="fade-in">
        <div class="page-head"><h2>{{ t('historyTitle') }}</h2><p>{{ t('historySub') }}</p></div>
        <div class="grid cols-2">
          <div class="card">
            <div class="card-title mb-8">{{ t('singleRuns') }}</div>
            <div class="empty" v-if="!historySingle.length"><div class="big">◷</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in historySingle" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.created_at) }} · {{ h.payload.grade }} · {{ h.payload.score }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c">{{ h.payload.title }}</div>
                <div class="tiny faint">{{ lang === 'zh' ? h.payload.summary_zh : h.payload.summary_en }}</div>
              </div>
            </div>
          </div>
          <div class="card">
            <div class="card-title mb-8">{{ t('batchRuns') }}</div>
            <div class="empty" v-if="!historyBatch.length"><div class="big">▤</div><div class="small">{{ t('noHistory') }}</div></div>
            <div class="timeline" v-else>
              <div class="tl-item" v-for="h in historyBatch" :key="h.id">
                <div class="between">
                  <div class="t">{{ UI.fmtDate(h.created_at) }} · {{ h.payload.count }} × · avg {{ h.payload.average }}</div>
                  <button class="btn sm ghost" @click="deleteRecord(h)">{{ t('delete') }}</button>
                </div>
                <div class="c mono small">{{ JSON.stringify(h.payload.distribution) }}</div>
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

    app.mount("#app");                                                            // 挂载到 #app
})();                                                                            // IIFE 结束
