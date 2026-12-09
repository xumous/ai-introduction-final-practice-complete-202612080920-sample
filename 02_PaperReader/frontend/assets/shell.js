/* ==========================================================================
   shell.js —— 平台前端外壳（登录、路由、侧边栏、顶栏、管理端、通知、主题）

   为什么要有这一层：
   1. 30 个项目共享同一套账号、导航、管理端与交互规范，业务页面只需要写自己的视图；
   2. 所有请求统一走 API 客户端，自动附带令牌、统一处理 401 与错误提示；
   3. 中英文切换、深浅主题、命令面板、通知、确认对话框等体验一次做好，处处复用。

   依赖：Vue 3 全局构建（本地文件）、ECharts（本地文件）。
   页面约定：pages/pages.js 在 shell.js 之前加载，向 window.ProjectPages 注册视图。
   ========================================================================== */

(function () {
    "use strict"; // ↑ 启用严格模式：把拼写错误、隐式全局变量等变成可发现的异常，减少调试成本。

    // ↓ 从全局 Vue 对象解构常用 API，后续代码更短、更清晰。
    const {createApp, reactive, computed, ref, watch, onMounted, onBeforeUnmount, nextTick} = Vue;

    /* ------------------------------------------------------------------
       一、全局状态
       ------------------------------------------------------------------ */
    // ↓ 用 reactive 创建响应式状态：任何组件读取它都会在变化时自动重新渲染。
    const state = reactive({
        // ↓ 登录令牌：从 localStorage 恢复，刷新页面后仍保持登录。
        token: localStorage.getItem("ai_practice_token") || "",
        // ↓ 当前用户对象（null 表示未登录）。
        user: null,
        // ↓ 应用信息（标题、主题色、端口等），由 /api/info 返回。
        info: null,
        // ↓ 是否完成初始化（信息 + 用户校验），未完成时显示启动页。
        ready: false,
        // ↓ 当前语言：默认英文（课程要求），用户选择会持久化。
        locale: localStorage.getItem("ai_practice_locale") || "en",
        // ↓ 当前主题。
        theme: localStorage.getItem("ai_practice_theme") || "light",
        // ↓ 当前路由（不含 #/）。
        route: location.hash.replace(/^#\/?/, "") || "",
        // ↓ 提示消息列表。
        toasts: [],
        // ↓ 公告列表。
        announcements: [],
        // ↓ 通知面板是否展开。
        notifOpen: false,
        // ↓ 用户菜单是否展开。
        userMenuOpen: false,
        // ↓ 命令面板是否展开。
        paletteOpen: false,
        // ↓ 命令面板搜索词。
        paletteQuery: "",
        // ↓ 确认对话框状态。
        confirmState: null,
        // ↓ 全局加载标记：初始化时使用。
        bootError: "",
    });

    // ↓ 提示消息自增 ID，保证每条消息唯一。
    let toastSeq = 0;

    // ↓ 读取项目页面定义；如果项目没有提供，则使用空对象兜底，保证外壳不会崩。
    const projectPages = window.ProjectPages || {views: [], i18n: {}};
    // ↑ 该约定让 pages.js 可以在不 import 的情况下扩展平台。

    /* ------------------------------------------------------------------
       二、API 客户端
       ------------------------------------------------------------------ */
    const API = {
        // ↓ 令牌由 state 统一持有；这里提供读写方法，便于未来切换存储方式。
        getToken() {
            // ↓ 返回当前令牌。
            return state.token;
        },

        // ↓ 核心请求方法：自动处理 JSON、令牌、401 与错误信息。
        async request(path, options = {}) {
            // ↓ 解构选项，给出默认值。
            const {method = "GET", body = null, headers = {}, raw = false} = options;
            // ↓ 复制请求头，避免修改调用方对象。
            const finalHeaders = Object.assign({}, headers);
            // ↓ 有令牌则附带 Authorization。
            if (state.token) {
                // ↓ Bearer 是标准的令牌认证格式。
                finalHeaders["Authorization"] = "Bearer " + state.token;
            }
            // ↓ 处理请求体：FormData 不设置 Content-Type（浏览器会自动加 boundary）。
            let payload = body;
            // ↓ 普通对象序列化为 JSON。
            if (body !== null && body !== undefined && !(body instanceof FormData)) {
                // ↓ 声明 JSON 类型。
                finalHeaders["Content-Type"] = "application/json";
                // ↓ 序列化。
                payload = JSON.stringify(body);
            }
            // ↓ 发起请求。
            let response;
            try {
                // ↓ fetch 是浏览器原生 API，无需第三方库。
                response = await fetch(path, {method, headers: finalHeaders, body: payload});
            } catch (err) {
                // ↓ 网络层失败（后端被关闭、端口错误）转换为可读错误。
                throw new Error(t("errors.network"));
            }
            // ↓ 401 表示令牌失效：自动清理登录状态并提示重新登录。
            if (response.status === 401) {
                // ↓ 清理令牌。
                clearSession(false);
                // ↓ 抛出错误，让调用方停止后续流程。
                throw new Error(t("errors.sessionExpired"));
            }
            // ↓ 读取响应体：优先按内容类型解析。
            const contentType = response.headers.get("content-type") || "";
            // ↓ 准备解析结果。
            let data;
            // ↓ JSON 响应。
            if (contentType.includes("application/json")) {
                // ↓ 解析 JSON；空响应兜底为空对象。
                data = await response.json().catch(function () {
                    return {};
                });
            } else {
                // ↓ 非 JSON 响应返回文本（例如导出文件、纯文本）。
                data = await response.text();
            }
            // ↓ 非 2xx 一律视为错误。
            if (!response.ok) {
                // ↓ 优先使用后端返回的 message；否则用状态码。
                const message = (data && data.message) || (typeof data === "string" ? data : "") || ("HTTP " + response.status);
                // ↓ 构造带状态码的错误对象，便于调用方按需处理。
                const error = new Error(message);
                // ↓ 附加状态码。
                error.status = response.status;
                // ↓ 附加后端错误码。
                error.code = data && data.error;
                // ↓ 抛出。
                throw error;
            }
            // ↓ 需要原始响应（下载文件）时直接返回。
            if (raw) {
                // ↓ 返回 Response 对象。
                return response;
            }
            // ↓ 其它情况返回解析后的数据。
            return data;
        },

        // ↓ 便捷方法：GET。
        get(path) {
            // ↓ 调用 request。
            return this.request(path);
        },

        // ↓ 便捷方法：POST。
        post(path, body) {
            // ↓ 调用 request。
            return this.request(path, {method: "POST", body});
        },

        // ↓ 便捷方法：PATCH。
        patch(path, body) {
            // ↓ 调用 request。
            return this.request(path, {method: "PATCH", body});
        },

        // ↓ 便捷方法：DELETE。
        del(path, body) {
            // ↓ 调用 request。
            return this.request(path, {method: "DELETE", body});
        },

        // ↓ 上传文件：构造 FormData，字段名必须是 file（后端约定）。
        async upload(file) {
            // ↓ 创建表单数据。
            const form = new FormData();
            // ↓ 追加文件。
            form.append("file", file);
            // ↓ 调用 POST /api/upload。
            return this.request("/api/upload", {method: "POST", body: form});
        },

        // ↓ 下载文件：返回 Blob，由调用方触发浏览器下载。
        async download(path, filename) {
            // ↓ 原始响应。
            const response = await this.request(path, {raw: true});
            // ↓ 转 Blob。
            const blob = await response.blob();
            // ↓ 创建临时 URL。
            const url = URL.createObjectURL(blob);
            // ↓ 创建隐藏的下载链接。
            const link = document.createElement("a");
            // ↓ 设置地址。
            link.href = url;
            // ↓ 设置文件名。
            link.download = filename || "download";
            // ↓ 插入文档（部分浏览器要求）。
            document.body.appendChild(link);
            // ↓ 触发点击。
            link.click();
            // ↓ 移除链接。
            link.remove();
            // ↓ 释放 URL，避免内存泄漏。
            setTimeout(function () {
                URL.revokeObjectURL(url);
            }, 1500);
        },
    };

    /* ------------------------------------------------------------------
       三、国际化
       ------------------------------------------------------------------ */
    // ↓ 平台内置文案：所有键都同时提供英文与中文。
    const BASE_I18N = {
        en: {
            "app.name": "AI Practice",
            "nav.workspace": "Workspace",
            "nav.account": "Account",
            "nav.admin": "Administration",
            "nav.profile": "Profile & Feedback",
            "nav.users": "User management",
            "nav.announcements": "Announcements",
            "nav.audit": "Audit log",
            "nav.system": "System health",
            "nav.data": "Data & export",
            "auth.signIn": "Sign in",
            "auth.createAccount": "Create account",
            "auth.username": "Username",
            "auth.password": "Password",
            "auth.displayName": "Display name",
            "auth.email": "Email (optional)",
            "auth.signInBtn": "Sign in to workspace",
            "auth.registerBtn": "Create account",
            "auth.demoHint": "Demo accounts",
            "auth.demoAdmin": "Administrator",
            "auth.demoUser": "Student / end user",
            "auth.demoNote": "Change the demo passwords after first sign-in.",
            "auth.feature1": "Offline-first AI: every model runs on this machine.",
            "auth.feature2": "Role-aware workspace for end users and administrators.",
            "auth.feature3": "Bilingual interface, keyboard shortcuts, and full audit trail.",
            "auth.brandFoot": "Final practice · Introduction to Artificial Intelligence",
            "topbar.search": "Search pages or actions",
            "topbar.notifications": "Notifications",
            "topbar.theme": "Toggle theme",
            "topbar.language": "Switch language",
            "topbar.signOut": "Sign out",
            "topbar.profile": "Profile",
            "topbar.admin": "Administration",
            "common.save": "Save",
            "common.cancel": "Cancel",
            "common.delete": "Delete",
            "common.edit": "Edit",
            "common.create": "Create",
            "common.search": "Search",
            "common.loading": "Loading…",
            "common.actions": "Actions",
            "common.status": "Status",
            "common.active": "Active",
            "common.disabled": "Disabled",
            "common.role": "Role",
            "common.admin": "Administrator",
            "common.user": "User",
            "common.createdAt": "Created",
            "common.lastLogin": "Last sign-in",
            "common.password": "Password",
            "common.resetPassword": "Reset password",
            "common.close": "Close",
            "common.export": "Export",
            "common.refresh": "Refresh",
            "common.total": "Total",
            "common.back": "Back",
            "common.copy": "Copy",
            "common.copied": "Copied to clipboard",
            "common.download": "Download",
            "common.upload": "Upload",
            "common.empty": "Nothing here yet",
            "common.emptyHint": "Use the actions above to create your first record.",
            "common.confirm": "Confirm",
            "common.yes": "Yes",
            "common.no": "No",
            "common.info": "Info",
            "common.success": "Success",
            "common.warning": "Warning",
            "common.danger": "Danger",
            "common.level": "Level",
            "common.title": "Title",
            "common.body": "Body",
            "common.name": "Name",
            "common.email": "Email",
            "common.rating": "Rating",
            "common.submit": "Submit",
            "common.typeToConfirm": "Type the phrase to confirm",
            "common.rows": "rows",
            "common.tables": "tables",
            "common.page": "Page",
            "common.of": "of",
            "common.previous": "Previous",
            "common.next": "Next",
            "common.you": "you",
            "errors.network": "Cannot reach the local backend. Is the application still running?",
            "errors.sessionExpired": "Your session expired. Please sign in again.",
            "profile.title": "Profile & feedback",
            "profile.subtitle": "Update your account, review uploads, and tell us what to improve.",
            "profile.account": "Account",
            "profile.update": "Update profile",
            "profile.password": "Change password",
            "profile.currentPassword": "Current password",
            "profile.newPassword": "New password",
            "profile.uploads": "Your uploads",
            "profile.noUploads": "No uploads yet.",
            "profile.feedback": "Send feedback",
            "profile.feedbackHint": "Your feedback is stored locally and visible to the administrator.",
            "profile.feedbackThanks": "Thank you for your feedback.",
            "profile.passwordChanged": "Password updated. Please sign in again.",
            "profile.updated": "Profile updated.",
            "admin.users.title": "User management",
            "admin.users.subtitle": "Create accounts, assign roles, reset passwords, and disable access.",
            "admin.users.create": "New user",
            "admin.users.editTitle": "Edit user",
            "admin.users.createTitle": "Create user",
            "admin.announcements.title": "Announcements",
            "admin.announcements.subtitle": "Publish short notices to every signed-in user.",
            "admin.announcements.new": "New announcement",
            "admin.audit.title": "Audit log",
            "admin.audit.subtitle": "Every sign-in and administrative action is recorded for traceability.",
            "admin.audit.clear": "Clear log",
            "admin.system.title": "System health",
            "admin.system.subtitle": "Live view of the local backend, storage, and runtime.",
            "admin.system.shutdown": "Shut down backend",
            "admin.system.openAddress": "Local address",
            "admin.system.memory": "Memory",
            "admin.system.disk": "Disk",
            "admin.system.uptime": "Uptime",
            "admin.system.sessions": "Active sessions",
            "admin.system.domainRows": "Domain records",
            "admin.system.users": "Users",
            "admin.system.cpu": "CPU cores",
            "admin.system.mode": "Runtime mode",
            "admin.system.port": "Port",
            "admin.system.version": "Version",
            "admin.system.python": "Python",
            "admin.data.title": "Data & export",
            "admin.data.subtitle": "Inspect table sizes, export a JSON snapshot, or reset domain data.",
            "admin.data.clear": "Clear domain data",
            "admin.data.clearHint": "This keeps accounts and announcements, but deletes all business records.",
            "admin.data.confirmWord": "CLEAR",
            "admin.data.exported": "Export started",
            "admin.data.cleared": "Domain data cleared",
            "admin.data.export": "Export all data",
            "toast.saved": "Saved",
            "toast.deleted": "Deleted",
            "toast.created": "Created",
            "toast.copied": "Copied",
            "palette.placeholder": "Jump to a page or action…",
            "palette.empty": "No matches",
            "boot.failed": "Failed to start the interface. Check that the backend is running.",
            "notif.empty": "No announcements.",
            "notif.markAll": "Mark all as read",
        },
        zh: {
            "app.name": "人工智能实践",
            "nav.workspace": "工作区",
            "nav.account": "账户",
            "nav.admin": "管理端",
            "nav.profile": "个人中心与反馈",
            "nav.users": "用户管理",
            "nav.announcements": "公告管理",
            "nav.audit": "审计日志",
            "nav.system": "系统健康",
            "nav.data": "数据与导出",
            "auth.signIn": "登录",
            "auth.createAccount": "注册账号",
            "auth.username": "用户名",
            "auth.password": "密码",
            "auth.displayName": "显示名称",
            "auth.email": "邮箱（选填）",
            "auth.signInBtn": "进入工作台",
            "auth.registerBtn": "创建账号",
            "auth.demoHint": "演示账号",
            "auth.demoAdmin": "管理员",
            "auth.demoUser": "学生 / 普通用户",
            "auth.demoNote": "首次登录后请尽快修改演示账号密码。",
            "auth.feature1": "离线优先：所有模型都在本机运行。",
            "auth.feature2": "用户端与管理端分离，权限清晰。",
            "auth.feature3": "中英双语、键盘快捷键与完整审计日志。",
            "auth.brandFoot": "期末实践 · 人工智能导论",
            "topbar.search": "搜索页面或操作",
            "topbar.notifications": "通知",
            "topbar.theme": "切换主题",
            "topbar.language": "切换语言",
            "topbar.signOut": "退出登录",
            "topbar.profile": "个人中心",
            "topbar.admin": "管理端",
            "common.save": "保存",
            "common.cancel": "取消",
            "common.delete": "删除",
            "common.edit": "编辑",
            "common.create": "创建",
            "common.search": "搜索",
            "common.loading": "加载中…",
            "common.actions": "操作",
            "common.status": "状态",
            "common.active": "启用",
            "common.disabled": "禁用",
            "common.role": "角色",
            "common.admin": "管理员",
            "common.user": "用户",
            "common.createdAt": "创建时间",
            "common.lastLogin": "最后登录",
            "common.password": "密码",
            "common.resetPassword": "重置密码",
            "common.close": "关闭",
            "common.export": "导出",
            "common.refresh": "刷新",
            "common.total": "共",
            "common.back": "返回",
            "common.copy": "复制",
            "common.copied": "已复制到剪贴板",
            "common.download": "下载",
            "common.upload": "上传",
            "common.empty": "暂时没有内容",
            "common.emptyHint": "使用上方操作创建第一条记录。",
            "common.confirm": "确认",
            "common.yes": "是",
            "common.no": "否",
            "common.info": "提示",
            "common.success": "成功",
            "common.warning": "警告",
            "common.danger": "危险",
            "common.level": "级别",
            "common.title": "标题",
            "common.body": "正文",
            "common.name": "名称",
            "common.email": "邮箱",
            "common.rating": "评分",
            "common.submit": "提交",
            "common.typeToConfirm": "请输入确认短语",
            "common.rows": "行",
            "common.tables": "张表",
            "common.page": "第",
            "common.of": "页，共",
            "common.previous": "上一页",
            "common.next": "下一页",
            "common.you": "你",
            "errors.network": "无法连接本地后端，请确认程序仍在运行。",
            "errors.sessionExpired": "登录已过期，请重新登录。",
            "profile.title": "个人中心与反馈",
            "profile.subtitle": "更新账号信息、查看上传记录，并告诉我们哪里需要改进。",
            "profile.account": "账户信息",
            "profile.update": "更新资料",
            "profile.password": "修改密码",
            "profile.currentPassword": "当前密码",
            "profile.newPassword": "新密码",
            "profile.uploads": "我的上传",
            "profile.noUploads": "还没有上传文件。",
            "profile.feedback": "提交反馈",
            "profile.feedbackHint": "反馈保存在本地数据库，管理员可以查看。",
            "profile.feedbackThanks": "感谢你的反馈。",
            "profile.passwordChanged": "密码已更新，请重新登录。",
            "profile.updated": "资料已更新。",
            "admin.users.title": "用户管理",
            "admin.users.subtitle": "创建账号、分配角色、重置密码、禁用访问。",
            "admin.users.create": "新建用户",
            "admin.users.editTitle": "编辑用户",
            "admin.users.createTitle": "创建用户",
            "admin.announcements.title": "公告管理",
            "admin.announcements.subtitle": "向所有已登录用户发布简短通知。",
            "admin.announcements.new": "发布公告",
            "admin.audit.title": "审计日志",
            "admin.audit.subtitle": "所有登录与管理操作都会记录，便于追溯。",
            "admin.audit.clear": "清空日志",
            "admin.system.title": "系统健康",
            "admin.system.subtitle": "实时查看本地后端、存储与运行环境。",
            "admin.system.shutdown": "关闭后端",
            "admin.system.openAddress": "本机地址",
            "admin.system.memory": "内存",
            "admin.system.disk": "磁盘",
            "admin.system.uptime": "运行时长",
            "admin.system.sessions": "活跃会话",
            "admin.system.domainRows": "业务记录",
            "admin.system.users": "用户数",
            "admin.system.cpu": "CPU 核心",
            "admin.system.mode": "运行模式",
            "admin.system.port": "端口",
            "admin.system.version": "版本",
            "admin.system.python": "Python",
            "admin.data.title": "数据与导出",
            "admin.data.subtitle": "查看各表规模、导出 JSON 快照或重置业务数据。",
            "admin.data.clear": "清空业务数据",
            "admin.data.clearHint": "账号与公告会保留，所有业务记录将被删除。",
            "admin.data.confirmWord": "CLEAR",
            "admin.data.exported": "已开始导出",
            "admin.data.cleared": "业务数据已清空",
            "admin.data.export": "导出全部数据",
            "toast.saved": "已保存",
            "toast.deleted": "已删除",
            "toast.created": "已创建",
            "toast.copied": "已复制",
            "palette.placeholder": "跳转到页面或操作…",
            "palette.empty": "没有匹配项",
            "boot.failed": "界面启动失败，请确认后端正在运行。",
            "notif.empty": "暂无公告。",
            "notif.markAll": "全部标为已读",
        },
    };

    // ↓ 合并项目自定义文案：项目优先，平台兜底。
    const I18N = {
        en: Object.assign({}, BASE_I18N.en, (projectPages.i18n && projectPages.i18n.en) || {}),
        zh: Object.assign({}, BASE_I18N.zh, (projectPages.i18n && projectPages.i18n.zh) || {}),
    };

    // ↓ 翻译函数：支持 {name} 占位符替换。
    function t(key, vars) {
        // ↓ 当前语言词典。
        const dict = I18N[state.locale] || I18N.en;
        // ↓ 取文案；缺失时回退英文，再回退键名。
        let text = dict[key] || I18N.en[key] || key;
        // ↓ 替换占位符。
        if (vars) {
            // ↓ 遍历变量。
            Object.keys(vars).forEach(function (name) {
                // ↓ 全局替换 {name}。
                text = text.replace(new RegExp("\\{" + name + "\\}", "g"), String(vars[name]));
            });
        }
        // ↓ 返回。
        return text;
    }

    // ↓ 切换语言并持久化。
    function setLocale(locale) {
        // ↓ 只接受 en/zh。
        state.locale = locale === "zh" ? "zh" : "en";
        // ↓ 写入 localStorage。
        localStorage.setItem("ai_practice_locale", state.locale);
        // ↓ 更新 <html lang>，帮助浏览器正确断词与朗读。
        document.documentElement.lang = state.locale;
    }

    // ↓ 应用主题。
    function applyTheme(theme) {
        // ↓ 规范化。
        state.theme = theme === "dark" ? "dark" : "light";
        // ↓ 写入 data 属性，CSS 通过 [data-theme="dark"] 覆盖令牌。
        document.documentElement.setAttribute("data-theme", state.theme);
        // ↓ 持久化。
        localStorage.setItem("ai_practice_theme", state.theme);
    }

    // ↓ 切换主题。
    function toggleTheme() {
        // ↓ 在深浅之间切换。
        applyTheme(state.theme === "dark" ? "light" : "dark");
    }

    /* ------------------------------------------------------------------
       四、提示、确认与工具函数
       ------------------------------------------------------------------ */

    // ↓ 弹出一条提示。
    function toast(message, type) {
        // ↓ 生成唯一 ID。
        const id = ++toastSeq;
        // ↓ 加入列表。
        state.toasts.push({id: id, message: message, type: type || "info"});
        // ↓ 3.6 秒后自动移除。
        setTimeout(function () {
            // ↓ 找到下标。
            const idx = state.toasts.findIndex(function (x) {
                return x.id === id;
            });
            // ↓ 存在则删除。
            if (idx >= 0) state.toasts.splice(idx, 1);
        }, 3600);
    }

    // ↓ 确认对话框：返回 Promise<boolean>，让业务代码可以 await。
    function confirmDialog(title, message, danger) {
        // ↓ 返回 Promise。
        return new Promise(function (resolve) {
            // ↓ 设置状态，触发渲染。
            state.confirmState = {
                title: title,
                message: message,
                danger: !!danger,
                resolve: resolve,
            };
        });
    }

    // ↓ 关闭确认框。
    function closeConfirm(result) {
        // ↓ 取出状态。
        const current = state.confirmState;
        // ↓ 清空。
        state.confirmState = null;
        // ↓ 回调。
        if (current && current.resolve) current.resolve(result);
    }

    // ↓ 格式化时间：把 UTC ISO 转成本地可读格式。
    function fmtDate(iso) {
        // ↓ 空值。
        if (!iso) return "—";
        // ↓ 解析。
        const date = new Date(iso);
        // ↓ 非法日期。
        if (isNaN(date.getTime())) return iso;
        // ↓ 使用浏览器本地时区。
        return date.toLocaleString(state.locale === "zh" ? "zh-CN" : "en-US", {
            year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
        });
    }

    // ↓ 格式化数字：大数字加千分位。
    function fmtNum(value) {
        // ↓ 空值。
        if (value === null || value === undefined) return "—";
        // ↓ 转数字。
        const num = Number(value);
        // ↓ 非数字。
        if (isNaN(num)) return String(value);
        // ↓ 千分位。
        return num.toLocaleString(state.locale === "zh" ? "zh-CN" : "en-US");
    }

    // ↓ 首字母头像。
    function initials(name) {
        // ↓ 空值兜底。
        const text = String(name || "?").trim();
        // ↓ 中文取最后一个字，英文取首字母。
        if (/[\u4e00-\u9fa5]/.test(text)) return text.slice(-1);
        // ↓ 英文取前两个单词首字母。
        const parts = text.split(/[\s_\-.]+/).filter(Boolean);
        // ↓ 拼接。
        return (parts[0] || "?").slice(0, 1).toUpperCase() + (parts[1] ? parts[1].slice(0, 1).toUpperCase() : "");
    }

    // ↓ 安全读取 localStorage 的已读公告集合。
    function readAnnouncementIds() {
        // ↓ try 包裹：隐私模式下 localStorage 可能抛异常。
        try {
            // ↓ 解析 JSON。
            return JSON.parse(localStorage.getItem("ai_practice_read_ann") || "[]");
        } catch (e) {
            // ↓ 失败返回空数组。
            return [];
        }
    }

    // ↓ 未读公告数量。
    const unreadCount = computed(function () {
        // ↓ 已读集合。
        const read = readAnnouncementIds();
        // ↓ 过滤未读。
        return state.announcements.filter(function (a) {
            return read.indexOf(a.id) < 0;
        }).length;
    });

    // ↓ 全部标记已读。
    function markAllRead() {
        // ↓ 所有公告 ID。
        const ids = state.announcements.map(function (a) {
            return a.id;
        });
        // ↓ 写入。
        localStorage.setItem("ai_practice_read_ann", JSON.stringify(ids));
        // ↓ 触发响应式更新（unreadCount 依赖 announcements 与 localStorage，这里手动刷新）。
        state.announcements = state.announcements.slice();
    }

    /* ------------------------------------------------------------------
       五、会话管理
       ------------------------------------------------------------------ */

    // ↓ 清理会话。
    function clearSession(showToast) {
        // ↓ 清空令牌。
        state.token = "";
        // ↓ 清空用户。
        state.user = null;
        // ↓ 删除持久化令牌。
        localStorage.removeItem("ai_practice_token");
        // ↓ 可选提示。
        if (showToast) toast(t("topbar.signOut"), "info");
    }

    // ↓ 登录成功后保存令牌。
    function setSession(token, user) {
        // ↓ 保存令牌。
        state.token = token;
        // ↓ 持久化。
        localStorage.setItem("ai_practice_token", token);
        // ↓ 保存用户。
        state.user = user;
    }

    // ↓ 拉取当前用户与公告；返回是否成功。
    async function bootstrapUser() {
        // ↓ 没有令牌直接返回。
        if (!state.token) return false;
        // ↓ try 包裹：令牌失效时安静清理，不弹错误。
        try {
            // ↓ 请求当前用户。
            const data = await API.get("/api/auth/me");
            // ↓ 保存用户。
            state.user = data.user;
            // ↓ 拉取公告。
            await loadAnnouncements();
            // ↓ 成功。
            return true;
        } catch (err) {
            // ↓ 失败清理令牌。
            clearSession(false);
            // ↓ 返回失败。
            return false;
        }
    }

    // ↓ 加载公告。
    async function loadAnnouncements() {
        // ↓ 未登录跳过。
        if (!state.user) return;
        // ↓ try 包裹：公告失败不应影响主流程。
        try {
            // ↓ 请求。
            const data = await API.get("/api/announcements");
            // ↓ 保存。
            state.announcements = data.items || [];
        } catch (err) {
            // ↓ 安静失败。
            state.announcements = [];
        }
    }

    /* ------------------------------------------------------------------
       六、图标库（内联 SVG，统一 1.8px 线宽）
       ------------------------------------------------------------------ */
    // ↓ 每个图标是若干 path 的 d 属性数组；统一 stroke 风格，避免 emoji 当图标。
    const ICONS = {
        grid: ["M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"],
        user: ["M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2", "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z"],
        users: ["M17 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2", "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M23 21v-2a4 4 0 0 0-3-3.87", "M16 3.13a4 4 0 0 1 0 7.75"],
        bell: ["M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9", "M13.7 21a2 2 0 0 1-3.4 0"],
        sun: ["M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z", "M12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"],
        moon: ["M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"],
        search: ["M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z", "M21 21l-4.35-4.35"],
        logout: ["M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4", "M16 17l5-5-5-5", "M21 12H9"],
        settings: ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.6-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.6-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H9a1.7 1.7 0 0 0 1-1.6V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9V9a1.7 1.7 0 0 0 1.6 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"],
        book: ["M4 19.5A2.5 2.5 0 0 1 6.5 17H20", "M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"],
        message: ["M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"],
        shield: ["M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"],
        database: ["M12 8c4.97 0 9-1.34 9-3s-4.03-3-9-3-9 1.34-9 3 4.03 3 9 3z", "M3 5v14c0 1.66 4.03 3 9 3s9-1.34 9-3V5", "M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3"],
        activity: ["M22 12h-4l-3 9L9 3l-3 9H2"],
        upload: ["M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4", "M17 8l-5-5-5 5", "M12 3v12"],
        download: ["M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4", "M7 10l5 5 5-5", "M12 15V3"],
        check: ["M20 6L9 17l-5-5"],
        x: ["M18 6L6 18", "M6 6l12 12"],
        plus: ["M12 5v14", "M5 12h14"],
        trash: ["M3 6h18", "M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2", "M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"],
        edit: ["M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7", "M18.5 2.5a2.1 2.1 0 0 1 3 3L12 15l-4 1 1-4z"],
        key: ["M21 2l-2 2", "M15.5 8.5L19 5", "M10.5 13.5L21 3", "M7 15a5 5 0 1 0 0 10 5 5 0 0 0 0-10z"],
        refresh: ["M23 4v6h-6", "M1 20v-6h6", "M3.5 9a9 9 0 0 1 14.9-3.4L23 10M1 14l4.6 4.4A9 9 0 0 0 20.5 15"],
        alert: ["M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z", "M12 9v4", "M12 17h.01"],
        send: ["M22 2L11 13", "M22 2l-7 20-4-9-9-4z"],
        file: ["M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z", "M14 2v6h6"],
        chart: ["M3 3v18h18", "M7 14l4-4 3 3 5-6"],
        home: ["M3 10l9-7 9 7v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z", "M9 22V12h6v10"],
        clock: ["M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z", "M12 6v6l4 2"],
        play: ["M5 3l14 9-14 9z"],
        spark: ["M12 2l1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8z"],
        copy: ["M20 9h-9a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-9a2 2 0 0 0-2-2z", "M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"],
        power: ["M18.4 6.6a9 9 0 1 1-12.8 0", "M12 2v10"],
        dot: ["M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2z"],
    };

    // ↓ 图标组件：根据 name 渲染对应路径。
    const Icon = {
        // ↓ 接收名称与尺寸。
        props: {
            name: {type: String, default: "dot"},
            size: {type: [Number, String], default: 18},
        },
        // ↓ 计算属性：取路径数组。
        computed: {
            paths() {
                // ↓ 找不到时用圆点兜底。
                return ICONS[this.name] || ICONS.dot;
            },
        },
        // ↓ 模板：纯 SVG，颜色继承 currentColor。
        template:
            '<svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
            '<path v-for="(d, i) in paths" :key="i" :d="d"></path></svg>',
    };

    /* ------------------------------------------------------------------
       七、登录 / 注册视图
       ------------------------------------------------------------------ */
    const LoginView = {
        // ↓ 组件名，便于调试。
        name: "LoginView",
        // ↓ 模板：左侧品牌叙事，右侧表单。
        template: `
      <div class="login">
        <div class="login-art">
          <div class="login-art-inner">
            <div class="brand" style="padding-left:0;">
              <div class="brand-mark">{{ brandMark }}</div>
              <div class="brand-text">
                <div class="brand-title">{{ title }}</div>
                <div class="brand-sub">LOCAL AI WORKSPACE</div>
              </div>
            </div>
            <h1>{{ title }}</h1>
            <p>{{ tagline }}</p>
            <div class="login-features">
              <div class="login-feature"><Icon name="check" /><span>{{ t('auth.feature1') }}</span></div>
              <div class="login-feature"><Icon name="check" /><span>{{ t('auth.feature2') }}</span></div>
              <div class="login-feature"><Icon name="check" /><span>{{ t('auth.feature3') }}</span></div>
            </div>
          </div>
          <div class="login-art-foot">{{ t('auth.brandFoot') }} · v{{ version }} · port {{ port }}</div>
        </div>
        <div class="login-panel">
          <div class="login-card">
            <div class="row" style="justify-content:flex-end;margin-bottom:10px;">
              <button class="icon-btn" @click="toggleTheme" :title="t('topbar.theme')">
                <Icon :name="state.theme === 'dark' ? 'sun' : 'moon'" />
              </button>
              <button class="btn btn-ghost btn-sm" @click="toggleLocale">{{ state.locale === 'zh' ? 'EN' : '中文' }}</button>
            </div>
            <h2>{{ mode === 'login' ? t('auth.signIn') : t('auth.createAccount') }}</h2>
            <p class="sub">{{ subtitle }}</p>
            <div class="auth-tabs">
              <button class="auth-tab" :class="{ active: mode === 'login' }" @click="switchMode('login')">{{ t('auth.signIn') }}</button>
              <button class="auth-tab" :class="{ active: mode === 'register' }" @click="switchMode('register')">{{ t('auth.createAccount') }}</button>
            </div>
            <div v-if="error" class="error-text" style="margin-bottom:12px;">{{ error }}</div>
            <form @submit.prevent="submit">
              <div class="field">
                <label class="label">{{ t('auth.username') }}</label>
                <input class="input" v-model.trim="form.username" autocomplete="username" required maxlength="32">
              </div>
              <div class="field">
                <label class="label">{{ t('auth.password') }}</label>
                <input class="input" type="password" v-model="form.password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" required maxlength="64">
              </div>
              <template v-if="mode === 'register'">
                <div class="field">
                  <label class="label">{{ t('auth.displayName') }}</label>
                  <input class="input" v-model.trim="form.display_name" maxlength="60">
                </div>
                <div class="field">
                  <label class="label">{{ t('auth.email') }}</label>
                  <input class="input" type="email" v-model.trim="form.email" maxlength="120">
                </div>
              </template>
              <button class="btn btn-primary btn-block" :disabled="loading" type="submit">
                <span v-if="loading" class="btn-spinner"></span>
                <span>{{ mode === 'login' ? t('auth.signInBtn') : t('auth.registerBtn') }}</span>
              </button>
            </form>
            <div class="demo-box">
              <div class="strong" style="margin-bottom:4px;">{{ t('auth.demoHint') }}</div>
              <div>{{ t('auth.demoAdmin') }}: <span class="mono">admin / admin123</span></div>
              <div>{{ t('auth.demoUser') }}: <span class="mono">demo / demo123</span></div>
              <div class="faint" style="margin-top:4px;">{{ t('auth.demoNote') }}</div>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                state: state,
                mode: "login",
                loading: false,
                error: "",
                form: {username: "", password: "", display_name: "", email: ""},
            };
        },
        // ↓ 计算属性：标题、副标题、品牌标记等。
        computed: {
            title() {
                // ↓ 根据语言选择中英文标题。
                return state.locale === "zh" ? (state.info?.title_zh || "人工智能实践") : (state.info?.title_en || "AI Practice");
            },
            tagline() {
                // ↓ 根据语言选择副标题。
                return state.locale === "zh" ? (state.info?.tagline_zh || "") : (state.info?.tagline_en || "");
            },
            subtitle() {
                // ↓ 登录/注册两种提示。
                return state.locale === "zh"
                    ? "使用本地账号进入工作台。所有数据保存在这台电脑上。"
                    : "Use your local account to enter the workspace. All data stays on this machine.";
            },
            brandMark() {
                // ↓ 品牌字母。
                return state.info?.brand_mark || "AI";
            },
            version() {
                // ↓ 版本号。
                return state.info?.version || "1.0.0";
            },
            port() {
                // ↓ 端口号。
                return state.info?.port || "";
            },
        },
        // ↓ 方法。
        methods: {
            t: t,
            toggleTheme: toggleTheme,
            toggleLocale() {
                // ↓ 在中英文间切换。
                setLocale(state.locale === "zh" ? "en" : "zh");
            },
            switchMode(mode) {
                // ↓ 切换表单模式并清空错误。
                this.mode = mode;
                this.error = "";
            },
            async submit() {
                // ↓ 防重复提交。
                if (this.loading) return;
                // ↓ 校验。
                if (!this.form.username || !this.form.password) {
                    this.error = state.locale === "zh" ? "请输入用户名与密码。" : "Please enter both username and password.";
                    return;
                }
                // ↓ 进入加载。
                this.loading = true;
                this.error = "";
                try {
                    // ↓ 根据模式调用不同接口。
                    const path = this.mode === "login" ? "/api/auth/login" : "/api/auth/register";
                    // ↓ 发送请求。
                    const data = await API.post(path, this.form);
                    // ↓ 保存会话。
                    setSession(data.token, data.user);
                    // ↓ 拉取完整用户信息与公告。
                    await bootstrapUser();
                    // ↓ 跳转默认页。
                    goDefault();
                    // ↓ 欢迎提示。
                    toast((state.locale === "zh" ? "欢迎，" : "Welcome, ") + (state.user?.display_name || ""), "success");
                } catch (err) {
                    // ↓ 展示后端返回的错误。
                    this.error = err.message || String(err);
                } finally {
                    // ↓ 结束加载。
                    this.loading = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       八、提示与确认组件
       ------------------------------------------------------------------ */
    const ToastHost = {
        // ↓ 组件名。
        name: "ToastHost",
        // ↓ 模板：固定右下角。
        template: `
      <div class="toast-host" aria-live="polite">
        <div v-for="item in state.toasts" :key="item.id" class="toast" :class="'toast-' + item.type">
          <Icon :name="item.type === 'error' ? 'alert' : (item.type === 'success' ? 'check' : 'spark')" :size="16" />
          <span>{{ item.message }}</span>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {state: state};
        },
    };

    const ConfirmDialog = {
        // ↓ 组件名。
        name: "ConfirmDialog",
        // ↓ 模板。
        template: `
      <div v-if="state.confirmState" class="modal-mask" @click.self="close(false)">
        <div class="modal" role="dialog" aria-modal="true">
          <div class="modal-head">
            <div class="modal-title">{{ state.confirmState.title }}</div>
            <button class="icon-btn" @click="close(false)" :aria-label="t('common.close')"><Icon name="x" /></button>
          </div>
          <div class="modal-body">
            <p class="muted" style="margin:0;">{{ state.confirmState.message }}</p>
          </div>
          <div class="modal-foot">
            <button class="btn btn-ghost" @click="close(false)">{{ t('common.cancel') }}</button>
            <button class="btn" :class="state.confirmState.danger ? 'btn-danger' : 'btn-primary'" @click="close(true)">{{ t('common.confirm') }}</button>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {state: state};
        },
        // ↓ 方法。
        methods: {
            t: t,
            close(result) {
                // ↓ 回调并关闭。
                closeConfirm(result);
            },
        },
    };

    /* ------------------------------------------------------------------
       九、命令面板（Ctrl+K）
       ------------------------------------------------------------------ */
    const CommandPalette = {
        // ↓ 组件名。
        name: "CommandPalette",
        // ↓ 模板。
        template: `
      <div class="modal-mask" @click.self="close">
        <div class="palette" role="dialog" aria-modal="true">
          <input ref="input" class="palette-input" v-model="query" :placeholder="t('palette.placeholder')" @keydown.esc="close" @keydown.enter="runFirst">
          <div class="palette-list">
            <button v-for="(item, idx) in filtered" :key="item.key" class="palette-item" :class="{ active: idx === active }" @click="run(item)">
              <Icon :name="item.icon" :size="16" />
              <span class="grow">{{ item.label }}</span>
              <span class="faint small">{{ item.group }}</span>
            </button>
            <div v-if="filtered.length === 0" class="empty" style="padding:26px;">
              <div class="empty-text">{{ t('palette.empty') }}</div>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {state: state, query: "", active: 0};
        },
        // ↓ 计算属性：可跳转项。
        computed: {
            items() {
                // ↓ 收集所有有权限的视图。
                return allViews().map(function (view) {
                    return {
                        key: view.key,
                        label: view.title(),
                        icon: view.icon || "grid",
                        group: view.group ? t(view.group) : "",
                    };
                });
            },
            filtered() {
                // ↓ 根据输入过滤（不区分大小写）。
                const q = this.query.trim().toLowerCase();
                // ↓ 无输入返回全部。
                if (!q) return this.items;
                // ↓ 过滤。
                return this.items.filter(function (item) {
                    return item.label.toLowerCase().indexOf(q) >= 0 || item.key.toLowerCase().indexOf(q) >= 0;
                });
            },
        },
        // ↓ 挂载后聚焦输入框。
        mounted() {
            // ↓ nextTick 等待 DOM 渲染完成。
            this.$nextTick(function () {
                // ↓ 聚焦。
                if (this.$refs.input) this.$refs.input.focus();
            });
        },
        // ↓ 方法。
        methods: {
            t: t,
            close() {
                // ↓ 关闭面板。
                state.paletteOpen = false;
            },
            run(item) {
                // ↓ 跳转并关闭。
                go(item.key);
                // ↓ 关闭。
                state.paletteOpen = false;
            },
            runFirst() {
                // ↓ 回车执行第一项。
                if (this.filtered.length) this.run(this.filtered[0]);
            },
        },
    };

    /* ------------------------------------------------------------------
       十、个人中心
       ------------------------------------------------------------------ */
    const ProfileView = {
        // ↓ 组件名。
        name: "ProfileView",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('profile.title') }}</h1>
            <p class="page-sub">{{ t('profile.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <span class="badge badge-accent">{{ state.user?.role === 'admin' ? t('common.admin') : t('common.user') }}</span>
          </div>
        </div>
        <div class="split">
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('profile.account') }}</div></div>
              <div class="card-body">
                <div class="form-row">
                  <div class="field">
                    <label class="label">{{ t('auth.username') }}</label>
                    <input class="input" :value="state.user?.username" disabled>
                  </div>
                  <div class="field">
                    <label class="label">{{ t('common.email') }}</label>
                    <input class="input" v-model.trim="profile.email" maxlength="120">
                  </div>
                </div>
                <div class="field">
                  <label class="label">{{ t('auth.displayName') }}</label>
                  <input class="input" v-model.trim="profile.display_name" maxlength="60">
                </div>
                <button class="btn btn-primary" :disabled="savingProfile" @click="saveProfile">
                  <span v-if="savingProfile" class="btn-spinner"></span>
                  <span>{{ t('profile.update') }}</span>
                </button>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('profile.password') }}</div></div>
              <div class="card-body">
                <div class="field">
                  <label class="label">{{ t('profile.currentPassword') }}</label>
                  <input class="input" type="password" v-model="pwd.old_password" autocomplete="current-password">
                </div>
                <div class="field">
                  <label class="label">{{ t('profile.newPassword') }}</label>
                  <input class="input" type="password" v-model="pwd.new_password" autocomplete="new-password">
                </div>
                <button class="btn btn-ghost" :disabled="savingPwd" @click="changePassword">
                  <span v-if="savingPwd" class="btn-spinner"></span>
                  <span>{{ t('profile.password') }}</span>
                </button>
              </div>
            </section>
          </div>
          <div class="stack">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('profile.uploads') }}</div></div>
              <div class="card-body flush">
                <div v-if="uploads.length === 0" class="empty">
                  <div class="empty-icon"><Icon name="file" /></div>
                  <div class="empty-text">{{ t('profile.noUploads') }}</div>
                </div>
                <div v-else class="table-wrap">
                  <table class="table">
                    <tbody>
                      <tr v-for="item in uploads" :key="item.id">
                        <td style="max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ item.original_name }}</td>
                        <td class="mono faint nowrap">{{ Math.round(item.size / 1024) }} KB</td>
                        <td class="nowrap"><button class="btn btn-sm btn-ghost" @click="download(item)">{{ t('common.download') }}</button></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('profile.feedback') }}</div></div>
              <div class="card-body">
                <p class="hint" style="margin-top:0;">{{ t('profile.feedbackHint') }}</p>
                <div class="field">
                  <label class="label">{{ t('common.rating') }}</label>
                  <select class="select" v-model.number="feedback.rating">
                    <option v-for="n in 5" :key="n" :value="n">{{ n }} ★</option>
                  </select>
                </div>
                <div class="field">
                  <textarea class="textarea" v-model.trim="feedback.content" maxlength="2000"></textarea>
                </div>
                <button class="btn btn-primary" :disabled="savingFeedback" @click="sendFeedback">
                  <span v-if="savingFeedback" class="btn-spinner"></span>
                  <span>{{ t('common.submit') }}</span>
                </button>
              </div>
            </section>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                state: state,
                profile: {display_name: state.user?.display_name || "", email: state.user?.email || ""},
                pwd: {old_password: "", new_password: ""},
                feedback: {rating: 5, content: ""},
                uploads: [],
                savingProfile: false,
                savingPwd: false,
                savingFeedback: false,
            };
        },
        // ↓ 挂载后加载上传列表。
        mounted() {
            // ↓ 异步加载，不阻塞渲染。
            this.loadUploads();
        },
        // ↓ 方法。
        methods: {
            t: t,
            async loadUploads() {
                // ↓ try 包裹，失败不打断页面。
                try {
                    // ↓ 请求。
                    const data = await API.get("/api/files");
                    // ↓ 保存。
                    this.uploads = data.items || [];
                } catch (err) {
                    // ↓ 安静失败。
                    this.uploads = [];
                }
            },
            async saveProfile() {
                // ↓ 防重复。
                if (this.savingProfile) return;
                // ↓ 加载。
                this.savingProfile = true;
                try {
                    // ↓ 请求。
                    const data = await API.post("/api/auth/profile", this.profile);
                    // ↓ 更新全局用户。
                    state.user = data.user;
                    // ↓ 提示。
                    toast(t("profile.updated"), "success");
                } catch (err) {
                    // ↓ 错误提示。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.savingProfile = false;
                }
            },
            async changePassword() {
                // ↓ 防重复。
                if (this.savingPwd) return;
                // ↓ 加载。
                this.savingPwd = true;
                try {
                    // ↓ 请求。
                    await API.post("/api/auth/change-password", this.pwd);
                    // ↓ 提示。
                    toast(t("profile.passwordChanged"), "success");
                    // ↓ 服务端已注销所有会话，这里清空本地状态回到登录页。
                    clearSession(false);
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.savingPwd = false;
                }
            },
            async sendFeedback() {
                // ↓ 内容不能为空。
                if (!this.feedback.content) {
                    toast(state.locale === "zh" ? "请先填写反馈内容。" : "Please write something first.", "error");
                    return;
                }
                // ↓ 防重复。
                if (this.savingFeedback) return;
                // ↓ 加载。
                this.savingFeedback = true;
                try {
                    // ↓ 请求。
                    await API.post("/api/feedback", this.feedback);
                    // ↓ 清空。
                    this.feedback.content = "";
                    // ↓ 提示。
                    toast(t("profile.feedbackThanks"), "success");
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.savingFeedback = false;
                }
            },
            download(item) {
                // ↓ 触发下载。
                API.download("/api/files/" + encodeURIComponent(item.stored_name), item.original_name);
            },
        },
    };

    /* ------------------------------------------------------------------
       十一、管理端：用户管理
       ------------------------------------------------------------------ */
    const AdminUsers = {
        // ↓ 组件名。
        name: "AdminUsers",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('admin.users.title') }}</h1>
            <p class="page-sub">{{ t('admin.users.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-primary" @click="openCreate"><Icon name="plus" :size="15" /> {{ t('admin.users.create') }}</button>
          </div>
        </div>
        <section class="card">
          <div class="card-body" style="padding-bottom:8px;">
            <div class="row" style="max-width:380px;">
              <input class="input" v-model.trim="q" :placeholder="t('common.search')" @keydown.enter="searchNow">
              <button class="btn btn-ghost" @click="searchNow"><Icon name="search" :size="15" /></button>
            </div>
          </div>
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="table-empty">{{ t('common.empty') }}</div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('auth.username') }}</th>
                    <th>{{ t('common.role') }}</th>
                    <th>{{ t('common.status') }}</th>
                    <th>{{ t('common.createdAt') }}</th>
                    <th>{{ t('common.lastLogin') }}</th>
                    <th class="right">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="user in items" :key="user.id">
                    <td>
                      <div class="row">
                        <div class="avatar" style="width:30px;height:30px;font-size:12px;">{{ initials(user.display_name) }}</div>
                        <div>
                          <div class="strong">{{ user.display_name }}</div>
                          <div class="faint small mono">@{{ user.username }}</div>
                        </div>
                      </div>
                    </td>
                    <td><span class="badge" :class="user.role === 'admin' ? 'badge-accent' : ''">{{ user.role === 'admin' ? t('common.admin') : t('common.user') }}</span></td>
                    <td><span class="badge" :class="user.active ? 'badge-success' : 'badge-danger'">{{ user.active ? t('common.active') : t('common.disabled') }}</span></td>
                    <td class="faint nowrap">{{ fmtDate(user.created_at) }}</td>
                    <td class="faint nowrap">{{ user.last_login ? fmtDate(user.last_login) : '—' }}</td>
                    <td>
                      <div class="table-actions">
                        <button class="btn btn-sm btn-ghost" @click="openEdit(user)">{{ t('common.edit') }}</button>
                        <button class="btn btn-sm btn-ghost" @click="openReset(user)">{{ t('common.resetPassword') }}</button>
                        <button class="btn btn-sm btn-danger" :disabled="user.id === state.user?.id" @click="remove(user)">{{ t('common.delete') }}</button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
        <div class="row between mt-16">
          <div class="faint small">{{ t('common.total') }} {{ total }}</div>
          <div class="row">
            <button class="btn btn-sm btn-ghost" :disabled="page <= 1" @click="prev">{{ t('common.previous') }}</button>
            <span class="small faint">{{ page }} / {{ maxPage }}</span>
            <button class="btn btn-sm btn-ghost" :disabled="page >= maxPage" @click="next">{{ t('common.next') }}</button>
          </div>
        </div>
        <div v-if="modal" class="modal-mask" @click.self="modal = null">
          <div class="modal" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ editing ? t('admin.users.editTitle') : t('admin.users.createTitle') }}</div>
              <button class="icon-btn" @click="modal = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="field">
                <label class="label">{{ t('auth.username') }}</label>
                <input class="input" v-model.trim="form.username" :disabled="!!editing" maxlength="32">
              </div>
              <div v-if="!editing" class="field">
                <label class="label">{{ t('common.password') }}</label>
                <input class="input" type="password" v-model="form.password" maxlength="64">
              </div>
              <div class="form-row">
                <div class="field">
                  <label class="label">{{ t('auth.displayName') }}</label>
                  <input class="input" v-model.trim="form.display_name" maxlength="60">
                </div>
                <div class="field">
                  <label class="label">{{ t('common.role') }}</label>
                  <select class="select" v-model="form.role">
                    <option value="user">{{ t('common.user') }}</option>
                    <option value="admin">{{ t('common.admin') }}</option>
                  </select>
                </div>
              </div>
              <div class="field">
                <label class="label">{{ t('common.email') }}</label>
                <input class="input" v-model.trim="form.email" maxlength="120">
              </div>
              <label v-if="editing" class="switch">
                <input type="checkbox" v-model="form.active">
                <span class="switch-track"></span>
                <span>{{ t('common.active') }}</span>
              </label>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="modal = null">{{ t('common.cancel') }}</button>
              <button class="btn btn-primary" :disabled="saving" @click="save">
                <span v-if="saving" class="btn-spinner"></span>
                <span>{{ t('common.save') }}</span>
              </button>
            </div>
          </div>
        </div>
        <div v-if="resetTarget" class="modal-mask" @click.self="resetTarget = null">
          <div class="modal" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('common.resetPassword') }} · {{ resetTarget.display_name }}</div>
              <button class="icon-btn" @click="resetTarget = null"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <div class="field">
                <label class="label">{{ t('common.password') }}</label>
                <input class="input" type="password" v-model="resetPassword" maxlength="64">
                <span class="hint">{{ state.locale === 'zh' ? '至少 6 位，包含字母与数字。' : 'At least 6 characters with letters and digits.' }}</span>
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="resetTarget = null">{{ t('common.cancel') }}</button>
              <button class="btn btn-primary" :disabled="saving" @click="doReset">{{ t('common.save') }}</button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                state: state,
                items: [],
                total: 0,
                page: 1,
                size: 10,
                q: "",
                loading: false,
                modal: null,
                editing: null,
                saving: false,
                form: {username: "", password: "", display_name: "", role: "user", email: "", active: true},
                resetTarget: null,
                resetPassword: "",
            };
        },
        // ↓ 计算属性：最大页数。
        computed: {
            maxPage() {
                // ↓ 至少 1 页。
                return Math.max(1, Math.ceil(this.total / this.size));
            },
        },
        // ↓ 挂载后加载。
        mounted() {
            // ↓ 拉取列表。
            this.load();
        },
        // ↓ 方法。
        methods: {
            t: t,
            fmtDate: fmtDate,
            initials: initials,
            async load() {
                // ↓ 加载状态。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await API.get("/api/admin/users?page=" + this.page + "&size=" + this.size + "&q=" + encodeURIComponent(this.q));
                    // ↓ 保存。
                    this.items = data.items || [];
                    this.total = data.total || 0;
                } catch (err) {
                    // ↓ 提示。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            searchNow() {
                // ↓ 回到第一页并加载。
                this.page = 1;
                this.load();
            },
            prev() {
                // ↓ 上一页。
                if (this.page > 1) {
                    this.page -= 1;
                    this.load();
                }
            },
            next() {
                // ↓ 下一页。
                if (this.page < this.maxPage) {
                    this.page += 1;
                    this.load();
                }
            },
            openCreate() {
                // ↓ 重置表单。
                this.editing = null;
                this.form = {username: "", password: "", display_name: "", role: "user", email: "", active: true};
                // ↓ 打开弹窗。
                this.modal = "create";
            },
            openEdit(user) {
                // ↓ 填充表单。
                this.editing = user;
                this.form = {
                    username: user.username,
                    password: "",
                    display_name: user.display_name,
                    role: user.role,
                    email: user.email,
                    active: user.active
                };
                // ↓ 打开弹窗。
                this.modal = "edit";
            },
            async save() {
                // ↓ 防重复。
                if (this.saving) return;
                // ↓ 加载。
                this.saving = true;
                try {
                    // ↓ 编辑使用 PATCH。
                    if (this.editing) {
                        // ↓ 只提交可修改字段。
                        await API.patch("/api/admin/users/" + this.editing.id, {
                            display_name: this.form.display_name,
                            role: this.form.role,
                            active: this.form.active,
                            email: this.form.email,
                        });
                    } else {
                        // ↓ 创建。
                        await API.post("/api/admin/users", this.form);
                    }
                    // ↓ 关闭弹窗。
                    this.modal = null;
                    // ↓ 提示。
                    toast(t("toast.saved"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            openReset(user) {
                // ↓ 设置目标并清空输入。
                this.resetTarget = user;
                this.resetPassword = "";
            },
            async doReset() {
                // ↓ 防重复。
                if (this.saving) return;
                // ↓ 加载。
                this.saving = true;
                try {
                    // ↓ 请求。
                    await API.post("/api/admin/users/" + this.resetTarget.id + "/reset-password", {password: this.resetPassword});
                    // ↓ 关闭。
                    this.resetTarget = null;
                    // ↓ 提示。
                    toast(t("toast.saved"), "success");
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            async remove(user) {
                // ↓ 二次确认。
                const ok = await confirmDialog(
                    t("common.delete"),
                    (state.locale === "zh" ? "确定删除用户 " : "Delete user ") + user.username + "?",
                    true
                );
                // ↓ 取消则返回。
                if (!ok) return;
                try {
                    // ↓ 请求。
                    await API.del("/api/admin/users/" + user.id);
                    // ↓ 提示。
                    toast(t("toast.deleted"), "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       十二、管理端：公告
       ------------------------------------------------------------------ */
    const AdminAnnouncements = {
        // ↓ 组件名。
        name: "AdminAnnouncements",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('admin.announcements.title') }}</h1>
            <p class="page-sub">{{ t('admin.announcements.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-primary" @click="openCreate"><Icon name="plus" :size="15" /> {{ t('admin.announcements.new') }}</button>
          </div>
        </div>
        <div class="grid grid-2">
          <section class="card">
            <div class="card-head"><div class="card-title">{{ editing ? t('common.edit') : t('common.create') }}</div></div>
            <div class="card-body">
              <div class="field">
                <label class="label">{{ t('common.title') }}</label>
                <input class="input" v-model.trim="form.title" maxlength="120">
              </div>
              <div class="field">
                <label class="label">{{ t('common.body') }}</label>
                <textarea class="textarea" v-model.trim="form.body" maxlength="4000"></textarea>
              </div>
              <div class="field">
                <label class="label">{{ t('common.level') }}</label>
                <select class="select" v-model="form.level">
                  <option value="info">{{ t('common.info') }}</option>
                  <option value="success">{{ t('common.success') }}</option>
                  <option value="warning">{{ t('common.warning') }}</option>
                  <option value="danger">{{ t('common.danger') }}</option>
                </select>
              </div>
              <div class="row">
                <button class="btn btn-primary" :disabled="saving" @click="save">
                  <span v-if="saving" class="btn-spinner"></span>
                  <span>{{ t('common.save') }}</span>
                </button>
                <button v-if="editing" class="btn btn-ghost" @click="resetForm">{{ t('common.cancel') }}</button>
              </div>
            </div>
          </section>
          <section class="card">
            <div class="card-head"><div class="card-title">{{ t('admin.announcements.title') }}</div></div>
            <div class="card-body" style="max-height:560px;overflow-y:auto;">
              <div v-if="items.length === 0" class="empty">
                <div class="empty-icon"><Icon name="bell" /></div>
                <div class="empty-text">{{ t('notif.empty') }}</div>
              </div>
              <div v-for="item in items" :key="item.id" class="card" style="margin-bottom:10px;box-shadow:none;">
                <div class="card-body" style="padding:12px 14px;">
                  <div class="between">
                    <div class="strong">{{ item.title }}</div>
                    <span class="badge" :class="'badge-' + (item.level === 'info' ? 'info' : item.level)">{{ t('common.' + item.level) }}</span>
                  </div>
                  <p class="muted small" style="margin:6px 0;">{{ item.body }}</p>
                  <div class="between">
                    <span class="faint small">{{ fmtDate(item.created_at) }} · {{ item.active ? t('common.active') : t('common.disabled') }}</span>
                    <div class="row">
                      <button class="btn btn-sm btn-ghost" @click="toggle(item)">{{ item.active ? t('common.disabled') : t('common.active') }}</button>
                      <button class="btn btn-sm btn-ghost" @click="edit(item)">{{ t('common.edit') }}</button>
                      <button class="btn btn-sm btn-danger" @click="remove(item)">{{ t('common.delete') }}</button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {
                state: state,
                items: [],
                form: {title: "", body: "", level: "info"},
                editing: null,
                saving: false,
            };
        },
        // ↓ 挂载加载。
        mounted() {
            // ↓ 拉取。
            this.load();
        },
        // ↓ 方法。
        methods: {
            t: t,
            fmtDate: fmtDate,
            async load() {
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    const data = await API.get("/api/admin/announcements");
                    // ↓ 保存。
                    this.items = data.items || [];
                } catch (err) {
                    // ↓ 提示。
                    toast(err.message, "error");
                }
            },
            openCreate() {
                // ↓ 清空表单。
                this.resetForm();
                // ↓ 滚动到表单位置（在双栏布局中左栏就是表单）。
                window.scrollTo({top: 0, behavior: "smooth"});
            },
            edit(item) {
                // ↓ 填充。
                this.editing = item;
                this.form = {title: item.title, body: item.body, level: item.level};
            },
            resetForm() {
                // ↓ 清空。
                this.editing = null;
                this.form = {title: "", body: "", level: "info"};
            },
            async save() {
                // ↓ 校验。
                if (!this.form.title || !this.form.body) {
                    toast(state.locale === "zh" ? "标题与正文不能为空。" : "Title and body are required.", "error");
                    return;
                }
                // ↓ 防重复。
                if (this.saving) return;
                // ↓ 加载。
                this.saving = true;
                try {
                    // ↓ 编辑或创建。
                    if (this.editing) {
                        await API.patch("/api/admin/announcements/" + this.editing.id, this.form);
                    } else {
                        await API.post("/api/admin/announcements", this.form);
                    }
                    // ↓ 提示。
                    toast(t("toast.saved"), "success");
                    // ↓ 清空并刷新。
                    this.resetForm();
                    this.load();
                    // ↓ 刷新通知列表，让当前用户立即看到。
                    loadAnnouncements();
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.saving = false;
                }
            },
            async toggle(item) {
                // ↓ 切换启用状态。
                try {
                    await API.patch("/api/admin/announcements/" + item.id, {active: !item.active});
                    this.load();
                } catch (err) {
                    toast(err.message, "error");
                }
            },
            async remove(item) {
                // ↓ 确认。
                const ok = await confirmDialog(t("common.delete"), item.title, true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 删除。
                    await API.del("/api/admin/announcements/" + item.id);
                    // ↓ 提示并刷新。
                    toast(t("toast.deleted"), "success");
                    this.load();
                    loadAnnouncements();
                } catch (err) {
                    toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       十三、管理端：审计日志
       ------------------------------------------------------------------ */
    const AdminAudit = {
        // ↓ 组件名。
        name: "AdminAudit",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('admin.audit.title') }}</h1>
            <p class="page-sub">{{ t('admin.audit.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-danger" @click="clear"><Icon name="trash" :size="15" /> {{ t('admin.audit.clear') }}</button>
          </div>
        </div>
        <section class="card">
          <div class="card-body" style="padding-bottom:8px;">
            <div class="row" style="max-width:420px;">
              <input class="input" v-model.trim="action" :placeholder="t('common.search')" @keydown.enter="searchNow">
              <button class="btn btn-ghost" @click="searchNow"><Icon name="search" :size="15" /></button>
            </div>
          </div>
          <div class="card-body flush">
            <div v-if="loading" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else-if="items.length === 0" class="table-empty">{{ t('common.empty') }}</div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead>
                  <tr>
                    <th>{{ t('common.createdAt') }}</th>
                    <th>{{ t('auth.username') }}</th>
                    <th>Action</th>
                    <th>Detail</th>
                    <th>IP</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in items" :key="row.id">
                    <td class="faint nowrap">{{ fmtDate(row.created_at) }}</td>
                    <td class="mono">{{ row.username || '—' }}</td>
                    <td><span class="badge badge-accent">{{ row.action }}</span></td>
                    <td class="muted" style="max-width:420px;">{{ row.detail }}</td>
                    <td class="faint mono">{{ row.ip || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
        <div class="row between mt-16">
          <div class="faint small">{{ t('common.total') }} {{ total }}</div>
          <div class="row">
            <button class="btn btn-sm btn-ghost" :disabled="page <= 1" @click="prev">{{ t('common.previous') }}</button>
            <span class="small faint">{{ page }} / {{ maxPage }}</span>
            <button class="btn btn-sm btn-ghost" :disabled="page >= maxPage" @click="next">{{ t('common.next') }}</button>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {state: state, items: [], total: 0, page: 1, size: 20, action: "", loading: false};
        },
        // ↓ 计算属性。
        computed: {
            maxPage() {
                // ↓ 最大页。
                return Math.max(1, Math.ceil(this.total / this.size));
            },
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            t: t,
            fmtDate: fmtDate,
            async load() {
                // ↓ 加载。
                this.loading = true;
                try {
                    // ↓ 请求。
                    const data = await API.get("/api/admin/audit?page=" + this.page + "&size=" + this.size + "&action=" + encodeURIComponent(this.action));
                    // ↓ 保存。
                    this.items = data.items || [];
                    this.total = data.total || 0;
                } catch (err) {
                    // ↓ 提示。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.loading = false;
                }
            },
            searchNow() {
                // ↓ 搜索。
                this.page = 1;
                this.load();
            },
            prev() {
                // ↓ 上一页。
                if (this.page > 1) {
                    this.page -= 1;
                    this.load();
                }
            },
            next() {
                // ↓ 下一页。
                if (this.page < this.maxPage) {
                    this.page += 1;
                    this.load();
                }
            },
            async clear() {
                // ↓ 确认。
                const ok = await confirmDialog(t("admin.audit.clear"), t("common.confirm") + "?", true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 清空。
                    await API.del("/api/admin/audit");
                    // ↓ 提示并刷新。
                    toast(t("toast.deleted"), "success");
                    this.page = 1;
                    this.load();
                } catch (err) {
                    toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       十四、管理端：系统健康
       ------------------------------------------------------------------ */
    const AdminSystem = {
        // ↓ 组件名。
        name: "AdminSystem",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('admin.system.title') }}</h1>
            <p class="page-sub">{{ t('admin.system.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-danger" @click="shutdown"><Icon name="power" :size="15" /> {{ t('admin.system.shutdown') }}</button>
          </div>
        </div>
        <div v-if="!stats" class="card"><div class="table-empty">{{ t('common.loading') }}</div></div>
        <template v-else>
          <div class="grid grid-4">
            <div class="card stat-card">
              <div class="stat-label">{{ t('admin.system.users') }}</div>
              <div class="stat-value">{{ fmtNum(stats.users.total) }}</div>
              <div class="stat-foot">{{ stats.users.admins }} {{ t('common.admin') }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('admin.system.sessions') }}</div>
              <div class="stat-value">{{ fmtNum(stats.sessions) }}</div>
              <div class="stat-foot">{{ t('admin.system.domainRows') }} {{ fmtNum(stats.domain_rows) }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('admin.system.uptime') }}</div>
              <div class="stat-value">{{ uptime }}</div>
              <div class="stat-foot">{{ t('admin.system.port') }} · {{ stats.system.port }}</div>
            </div>
            <div class="card stat-card">
              <div class="stat-label">{{ t('admin.system.mode') }}</div>
              <div class="stat-value" style="font-size:20px;">{{ stats.system.mode }}</div>
              <div class="stat-foot">{{ t('admin.system.version') }} · {{ stats.app.version }}</div>
            </div>
          </div>
          <div class="grid grid-2 mt-16">
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('admin.system.memory') }}</div></div>
              <div class="card-body">
                <div class="between small">
                  <span>{{ fmtNum(stats.system.memory.used_mb) }} MB / {{ fmtNum(stats.system.memory.total_mb) }} MB</span>
                  <span class="mono">{{ stats.system.memory.percent }}%</span>
                </div>
                <div class="bar"><div class="bar-fill" :style="{ width: stats.system.memory.percent + '%' }"></div></div>
                <div class="between small mt-16">
                  <span>{{ t('admin.system.disk') }}</span>
                  <span class="mono">{{ stats.system.disk.free_gb }} GB free / {{ stats.system.disk.total_gb }} GB</span>
                </div>
                <div class="bar"><div class="bar-fill" :style="{ width: diskPercent + '%' }"></div></div>
                <div class="divider"></div>
                <div class="kv"><span class="faint">{{ t('admin.system.openAddress') }}</span><span class="mono">{{ address }}</span></div>
                <div class="kv"><span class="faint">{{ t('admin.system.cpu') }}</span><span class="mono">{{ stats.system.cpu_count }}</span></div>
                <div class="kv"><span class="faint">{{ t('admin.system.python') }}</span><span class="mono">{{ stats.system.python }}</span></div>
                <button class="btn btn-ghost btn-sm mt-8" @click="copyAddress"><Icon name="copy" :size="14" /> {{ t('common.copy') }}</button>
              </div>
            </section>
            <section class="card">
              <div class="card-head"><div class="card-title">{{ t('common.tables') }}</div></div>
              <div class="card-body flush">
                <div class="table-wrap" style="max-height:360px;overflow-y:auto;">
                  <table class="table">
                    <thead><tr><th>Table</th><th class="right">{{ t('common.rows') }}</th></tr></thead>
                    <tbody>
                      <tr v-for="table in stats.tables" :key="table.table">
                        <td class="mono">{{ table.table }}</td>
                        <td class="right mono">{{ fmtNum(table.count) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          </div>
        </template>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {state: state, stats: null, timer: null};
        },
        // ↓ 计算属性。
        computed: {
            uptime() {
                // ↓ 秒转可读格式。
                const sec = (this.stats && this.stats.system.uptime_seconds) || 0;
                // ↓ 小时。
                const h = Math.floor(sec / 3600);
                // ↓ 分钟。
                const m = Math.floor((sec % 3600) / 60);
                // ↓ 返回。
                return h + "h " + m + "m";
            },
            diskPercent() {
                // ↓ 已用比例。
                if (!this.stats) return 0;
                // ↓ 计算。
                const d = this.stats.system.disk;
                // ↓ 返回百分比。
                return Math.round(((d.total_gb - d.free_gb) / Math.max(d.total_gb, 0.1)) * 100);
            },
            address() {
                // ↓ 本机地址。
                return "http://127.0.0.1:" + (this.stats?.system.port || "");
            },
        },
        // ↓ 挂载后加载，并每 8 秒自动刷新。
        mounted() {
            // ↓ 首次加载。
            this.load();
            // ↓ 定时器：让系统健康页接近实时。
            this.timer = setInterval(this.load, 8000);
        },
        // ↓ 卸载时清理定时器。
        beforeUnmount() {
            // ↓ 清除。
            if (this.timer) clearInterval(this.timer);
        },
        // ↓ 方法。
        methods: {
            t: t,
            fmtNum: fmtNum,
            async load() {
                // ↓ try 包裹。
                try {
                    // ↓ 请求。
                    this.stats = await API.get("/api/admin/stats");
                } catch (err) {
                    // ↓ 提示。
                    toast(err.message, "error");
                }
            },
            copyAddress() {
                // ↓ 复制地址。
                copyText(this.address);
            },
            async shutdown() {
                // ↓ 二次确认。
                const ok = await confirmDialog(t("admin.system.shutdown"), t("common.confirm") + "?", true);
                // ↓ 取消。
                if (!ok) return;
                try {
                    // ↓ 请求。
                    await API.post("/api/admin/shutdown", {});
                    // ↓ 提示。
                    toast(state.locale === "zh" ? "后端已关闭。可以关闭此页面。" : "Backend stopped. You can close this page.", "info");
                } catch (err) {
                    // ↓ 提示。
                    toast(err.message, "error");
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       十五、管理端：数据与导出
       ------------------------------------------------------------------ */
    const AdminData = {
        // ↓ 组件名。
        name: "AdminData",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ t('admin.data.title') }}</h1>
            <p class="page-sub">{{ t('admin.data.subtitle') }}</p>
          </div>
          <div class="page-actions">
            <button class="btn btn-ghost" @click="load"><Icon name="refresh" :size="15" /> {{ t('common.refresh') }}</button>
            <button class="btn btn-primary" @click="exportData"><Icon name="download" :size="15" /> {{ t('admin.data.export') }}</button>
            <button class="btn btn-danger" @click="openClear"><Icon name="database" :size="15" /> {{ t('admin.data.clear') }}</button>
          </div>
        </div>
        <section class="card">
          <div class="card-head"><div class="card-title">{{ t('common.tables') }}</div></div>
          <div class="card-body flush">
            <div v-if="!stats" class="table-empty">{{ t('common.loading') }}</div>
            <div v-else class="table-wrap">
              <table class="table">
                <thead><tr><th>Table</th><th class="right">{{ t('common.rows') }}</th></tr></thead>
                <tbody>
                  <tr v-for="table in stats.tables" :key="table.table">
                    <td class="mono">{{ table.table }}</td>
                    <td class="right mono">{{ fmtNum(table.count) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
        <div v-if="clearOpen" class="modal-mask" @click.self="clearOpen = false">
          <div class="modal" role="dialog" aria-modal="true">
            <div class="modal-head">
              <div class="modal-title">{{ t('admin.data.clear') }}</div>
              <button class="icon-btn" @click="clearOpen = false"><Icon name="x" /></button>
            </div>
            <div class="modal-body">
              <p class="muted" style="margin-top:0;">{{ t('admin.data.clearHint') }}</p>
              <div class="field">
                <label class="label">{{ t('common.typeToConfirm') }}: <span class="mono">{{ t('admin.data.confirmWord') }}</span></label>
                <input class="input" v-model.trim="confirmText" :placeholder="t('admin.data.confirmWord')">
              </div>
            </div>
            <div class="modal-foot">
              <button class="btn btn-ghost" @click="clearOpen = false">{{ t('common.cancel') }}</button>
              <button class="btn btn-danger" :disabled="confirmText !== t('admin.data.confirmWord') || clearing" @click="clearData">
                <span v-if="clearing" class="btn-spinner"></span>
                <span>{{ t('common.confirm') }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {state: state, stats: null, clearOpen: false, confirmText: "", clearing: false};
        },
        // ↓ 挂载。
        mounted() {
            // ↓ 加载。
            this.load();
        },
        // ↓ 方法。
        methods: {
            t: t,
            fmtNum: fmtNum,
            async load() {
                // ↓ 请求统计。
                try {
                    this.stats = await API.get("/api/admin/stats");
                } catch (err) {
                    toast(err.message, "error");
                }
            },
            async exportData() {
                // ↓ 触发下载。
                try {
                    const name = "export_" + new Date().toISOString().slice(0, 10) + ".json";
                    await API.download("/api/admin/export", name);
                    toast(t("admin.data.exported"), "success");
                } catch (err) {
                    toast(err.message, "error");
                }
            },
            openClear() {
                // ↓ 打开弹窗并清空输入。
                this.confirmText = "";
                this.clearOpen = true;
            },
            async clearData() {
                // ↓ 防重复。
                if (this.clearing) return;
                // ↓ 加载。
                this.clearing = true;
                try {
                    // ↓ 请求。
                    const data = await API.post("/api/admin/data/clear", {confirm: this.confirmText});
                    // ↓ 关闭。
                    this.clearOpen = false;
                    // ↓ 提示。
                    toast(t("admin.data.cleared") + " (" + (data.cleared || []).length + ")", "success");
                    // ↓ 刷新。
                    this.load();
                } catch (err) {
                    // ↓ 错误。
                    toast(err.message, "error");
                } finally {
                    // ↓ 结束。
                    this.clearing = false;
                }
            },
        },
    };

    /* ------------------------------------------------------------------
       十六、视图注册表
       ------------------------------------------------------------------ */
    // ↓ 个人中心视图定义。
    const PROFILE_VIEW = {
        key: "profile",
        icon: "user",
        group: "nav.account",
        roles: ["user", "admin"],
        component: ProfileView,
        title() {
            // ↓ 中英文标题。
            return t("nav.profile");
        },
    };

    // ↓ 管理端视图定义。
    const ADMIN_VIEWS = [
        {
            key: "admin-users",
            icon: "users",
            group: "nav.admin",
            roles: ["admin"],
            component: AdminUsers,
            title: function () {
                return t("nav.users");
            }
        },
        {
            key: "admin-announcements",
            icon: "bell",
            group: "nav.admin",
            roles: ["admin"],
            component: AdminAnnouncements,
            title: function () {
                return t("nav.announcements");
            }
        },
        {
            key: "admin-audit",
            icon: "shield",
            group: "nav.admin",
            roles: ["admin"],
            component: AdminAudit,
            title: function () {
                return t("nav.audit");
            }
        },
        {
            key: "admin-system",
            icon: "activity",
            group: "nav.admin",
            roles: ["admin"],
            component: AdminSystem,
            title: function () {
                return t("nav.system");
            }
        },
        {
            key: "admin-data",
            icon: "database",
            group: "nav.admin",
            roles: ["admin"],
            component: AdminData,
            title: function () {
                return t("nav.data");
            }
        },
    ];

    // ↓ 把项目自定义视图规范化，补齐默认字段。
    function normalizeProjectViews() {
        // ↓ 读取。
        const views = (projectPages.views || []).slice();
        // ↓ 逐个规范化。
        return views.map(function (view) {
            // ↓ 标题函数。
            const titleFn = view.title || function () {
                // ↓ 从 label 对象取。
                const label = view.label || {};
                // ↓ 按语言返回。
                return state.locale === "zh" ? (label.zh || label.en || view.key) : (label.en || label.zh || view.key);
            };
            // ↓ 返回规范化对象。
            return {
                key: view.key,
                icon: view.icon || "grid",
                group: "nav.workspace",
                roles: view.roles || ["user", "admin"],
                component: view.component,
                title: titleFn,
            };
        });
    }

    // ↓ 所有视图（项目 + 个人 + 管理端）。
    function allViews() {
        // ↓ 拼接。
        return normalizeProjectViews().concat([PROFILE_VIEW], ADMIN_VIEWS);
    }

    // ↓ 判断当前用户是否有权限访问某个视图。
    function canAccess(view) {
        // ↓ 未登录一律无权限。
        if (!state.user) return false;
        // ↓ 管理员拥有所有权限。
        if (state.user.role === "admin") return true;
        // ↓ 普通用户检查角色列表。
        return (view.roles || []).indexOf("user") >= 0;
    }

    // ↓ 跳转到指定视图。
    function go(key) {
        // ↓ 更新状态。
        state.route = key;
        // ↓ 更新地址栏（hash 路由无需服务器配合）。
        location.hash = "#/" + key;
    }

    // ↓ 默认视图的 key。
    function defaultViewKey() {
        // ↓ 未登录时直接使用项目首页，让地址栏保持合理（登录后才做权限过滤）。
        if (!state.user) return projectPages.home || "profile";
        // ↓ 优先使用项目声明的首页。
        const home = projectPages.home || (state.info && state.info.default_view);
        // ↓ 权限内视图列表。
        const views = allViews();
        // ↓ 如果 home 可访问则使用。
        if (home) {
            // ↓ 查找。
            const found = views.find(function (v) {
                return v.key === home;
            });
            // ↓ 找到且可访问。
            if (found && canAccess(found)) return home;
        }
        // ↓ 否则使用第一个可访问的项目视图。
        const first = views.find(canAccess);
        // ↓ 返回 key。
        return first ? first.key : "profile";
    }

    // ↓ 跳到默认页。
    function goDefault() {
        // ↓ 计算 key。
        const key = defaultViewKey();
        // ↓ 如果当前就是默认页则不重复跳转。
        if (state.route !== key) go(key);
    }

    // ↓ 复制文本到剪贴板，带降级方案。
    function copyText(text) {
        // ↓ 优先使用现代 API。
        if (navigator.clipboard && window.isSecureContext) {
            // ↓ 写入。
            navigator.clipboard.writeText(text).then(function () {
                // ↓ 提示。
                toast(t("common.copied"), "success");
            }).catch(function () {
                // ↓ 失败走降级。
                fallbackCopy(text);
            });
        } else {
            // ↓ 降级。
            fallbackCopy(text);
        }
    }

    // ↓ 降级复制：创建临时 textarea 并选中复制。
    function fallbackCopy(text) {
        // ↓ 创建。
        const area = document.createElement("textarea");
        // ↓ 赋值。
        area.value = text;
        // ↓ 移出屏幕。
        area.style.position = "fixed";
        area.style.left = "-9999px";
        // ↓ 插入。
        document.body.appendChild(area);
        // ↓ 选中。
        area.select();
        // ↓ 尝试复制。
        try {
            document.execCommand("copy");
            // ↓ 提示。
            toast(t("common.copied"), "success");
        } catch (e) {
            // ↓ 失败提示。
            toast(text, "info");
        }
        // ↓ 移除。
        area.remove();
    }

    // ↓ 根据主色派生深色与浅色变体。
    function applyAccent(accent) {
        // ↓ 非十六进制则忽略。
        if (!accent || accent.charAt(0) !== "#") return;
        // ↓ 设置主色。
        document.documentElement.style.setProperty("--accent", accent);
        // ↓ 解析 RGB。
        const hex = accent.replace("#", "");
        // ↓ 支持三位缩写。
        const full = hex.length === 3 ? hex.split("").map(function (c) {
            return c + c;
        }).join("") : hex;
        // ↓ 解析。
        const r = parseInt(full.slice(0, 2), 16);
        const g = parseInt(full.slice(2, 4), 16);
        const b = parseInt(full.slice(4, 6), 16);
        // ↓ 派生深色：每个通道乘以 0.82。
        const deep = "rgb(" + Math.round(r * 0.82) + "," + Math.round(g * 0.82) + "," + Math.round(b * 0.82) + ")";
        // ↓ 派生浅色：与白色混合 90%。
        const soft = "rgb(" + Math.round(r * 0.1 + 255 * 0.9) + "," + Math.round(g * 0.1 + 255 * 0.9) + "," + Math.round(b * 0.1 + 255 * 0.9) + ")";
        // ↓ 写入变量。
        document.documentElement.style.setProperty("--accent-deep", deep);
        document.documentElement.style.setProperty("--accent-soft", soft);
    }

    // ↓ 图表助手：初始化 ECharts 并监听容器尺寸变化。
    function makeChart(el, option) {
        // ↓ 防御：元素不存在或 ECharts 未加载。
        if (!el || typeof echarts === "undefined") return null;
        // ↓ 初始化。
        const instance = echarts.init(el, null, {renderer: "canvas"});
        // ↓ 设置配置。
        instance.setOption(option || {});
        // ↓ 尺寸变化时自适应。
        const observer = new ResizeObserver(function () {
            instance.resize();
        });
        // ↓ 观察容器。
        observer.observe(el);
        // ↓ 记录，便于组件卸载时释放。
        el.__chart = instance;
        el.__chartObserver = observer;
        // ↓ 返回实例。
        return instance;
    }

    /* ------------------------------------------------------------------
       十七、应用外壳
       ------------------------------------------------------------------ */
    const App = {
        // ↓ 组件名。
        name: "App",
        // ↓ 模板。
        template: `
      <div v-if="!state.ready" class="boot-screen">
        <div class="boot-spinner"></div>
        <p class="boot-text">{{ state.bootError || t('common.loading') }}</p>
      </div>
      <template v-else>
        <div v-if="state.user" class="app">
          <aside class="sidebar">
            <div class="brand">
              <div class="brand-mark">{{ brandMark }}</div>
              <div class="brand-text">
                <div class="brand-title">{{ title }}</div>
                <div class="brand-sub">{{ domainLabel }}</div>
              </div>
            </div>
            <nav class="nav">
              <div v-for="group in groups" :key="group.label" class="nav-group">
                <div class="nav-label">{{ t(group.label) }}</div>
                <button v-for="view in group.items" :key="view.key" class="nav-item" :class="{ active: state.route === view.key }" @click="go(view.key)">
                  <Icon :name="view.icon" class="nav-icon" />
                  <span>{{ view.title() }}</span>
                </button>
              </div>
            </nav>
            <div class="sidebar-foot">
              <div class="user-chip">
                <div class="avatar">{{ initials(state.user.display_name || state.user.username) }}</div>
                <div class="user-meta">
                  <div class="user-name">{{ state.user.display_name }}</div>
                  <div class="user-role">{{ state.user.role === 'admin' ? t('common.admin') : t('common.user') }}</div>
                </div>
                <button class="icon-btn" style="width:28px;height:28px;" @click="logout" :title="t('topbar.signOut')">
                  <Icon name="logout" :size="15" />
                </button>
              </div>
            </div>
          </aside>
          <div class="main">
            <header class="topbar">
              <div class="topbar-left">
                <div class="topbar-title">{{ currentView ? currentView.title() : t('app.name') }}</div>
                <div class="topbar-sub">{{ title }}</div>
              </div>
              <div class="topbar-right">
                <button class="search-trigger" @click="openPalette">
                  <Icon name="search" :size="15" />
                  <span>{{ t('topbar.search') }}</span>
                  <span class="kbd">Ctrl K</span>
                </button>
                <div style="position:relative;">
                  <button class="icon-btn" @click="toggleNotif" :title="t('topbar.notifications')" style="position:relative;">
                    <Icon name="bell" />
                    <span v-if="unread > 0" class="notif-dot"></span>
                  </button>
                  <div v-if="state.notifOpen" class="dropdown-scrim" @click="state.notifOpen = false"></div>
                  <div v-if="state.notifOpen" class="dropdown" style="width:340px;">
                    <div class="dropdown-head">
                      <span class="strong">{{ t('topbar.notifications') }}</span>
                      <button class="btn btn-sm btn-ghost" @click="markAllRead">{{ t('notif.markAll') }}</button>
                    </div>
                    <div v-if="state.announcements.length === 0" class="dropdown-empty">{{ t('notif.empty') }}</div>
                    <div v-else class="dropdown-list">
                      <div v-for="item in state.announcements" :key="item.id" class="dropdown-item" style="align-items:flex-start;">
                        <span class="badge" :class="'badge-' + (item.level === 'info' ? 'info' : item.level)" style="margin-top:2px;">{{ t('common.' + item.level) }}</span>
                        <div>
                          <div class="strong">{{ item.title }}</div>
                          <div class="small muted" style="white-space:pre-wrap;">{{ item.body }}</div>
                          <div class="faint small">{{ fmtDate(item.created_at) }}</div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
                <button class="icon-btn" @click="toggleLocale" :title="t('topbar.language')">
                  <span class="mono" style="font-size:12px;">{{ state.locale === 'zh' ? 'EN' : '中' }}</span>
                </button>
                <button class="icon-btn" @click="toggleTheme" :title="t('topbar.theme')">
                  <Icon :name="state.theme === 'dark' ? 'sun' : 'moon'" />
                </button>
                <div style="position:relative;">
                  <button class="avatar" style="border:none;cursor:pointer;" @click="state.userMenuOpen = !state.userMenuOpen">
                    {{ initials(state.user.display_name || state.user.username) }}
                  </button>
                  <div v-if="state.userMenuOpen" class="dropdown-scrim" @click="state.userMenuOpen = false"></div>
                  <div v-if="state.userMenuOpen" class="dropdown" style="width:220px;">
                    <div class="dropdown-item" @click="go('profile'); state.userMenuOpen = false;">
                      <Icon name="user" :size="15" /><span>{{ t('topbar.profile') }}</span>
                    </div>
                    <div v-if="state.user.role === 'admin'" class="dropdown-item" @click="go('admin-system'); state.userMenuOpen = false;">
                      <Icon name="activity" :size="15" /><span>{{ t('topbar.admin') }}</span>
                    </div>
                    <div class="divider" style="margin:6px 0;"></div>
                    <div class="dropdown-item" @click="logout">
                      <Icon name="logout" :size="15" /><span>{{ t('topbar.signOut') }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </header>
            <component v-if="currentView" :is="currentView.component" :key="state.route"></component>
          </div>
        </div>
        <LoginView v-else />
        <ToastHost />
        <ConfirmDialog />
        <CommandPalette v-if="state.paletteOpen" />
      </template>
    `,
        // ↓ 数据。
        data() {
            return {state: state};
        },
        // ↓ 计算属性。
        computed: {
            title() {
                // ↓ 按语言取标题。
                return state.locale === "zh" ? (state.info?.title_zh || "人工智能实践") : (state.info?.title_en || "AI Practice");
            },
            brandMark() {
                // ↓ 品牌标记。
                return state.info?.brand_mark || "AI";
            },
            domainLabel() {
                // ↓ 领域标签。
                return (state.info?.domain || "ai").toUpperCase();
            },
            groups() {
                // ↓ 当前用户可访问的视图。
                const views = allViews().filter(canAccess);
                // ↓ 分组定义。
                const defs = [
                    {label: "nav.workspace", key: "nav.workspace"},
                    {label: "nav.account", key: "nav.account"},
                    {label: "nav.admin", key: "nav.admin"},
                ];
                // ↓ 组装。
                return defs.map(function (def) {
                    return {
                        label: def.label, items: views.filter(function (v) {
                            return v.group === def.key;
                        })
                    };
                }).filter(function (g) {
                    return g.items.length > 0;
                });
            },
            currentView() {
                // ↓ 查找当前路由。
                const views = allViews();
                // ↓ 优先精确匹配。
                const found = views.find(function (v) {
                    return v.key === state.route;
                });
                // ↓ 如果无权限则回退到默认。
                if (found && canAccess(found)) return found;
                // ↓ 默认。
                const fallback = views.find(canAccess);
                // ↓ 返回。
                return fallback || null;
            },
            unread() {
                // ↓ 未读数。
                return unreadCount.value;
            },
        },
        // ↓ 挂载：初始化应用。
        mounted() {
            // ↓ 启动。
            this.init();
            // ↓ 监听地址变化（浏览器前进/后退）。
            window.addEventListener("hashchange", this.onHashChange);
        },
        // ↓ 卸载时清理监听。
        beforeUnmount() {
            // ↓ 移除。
            window.removeEventListener("hashchange", this.onHashChange);
        },
        // ↓ 方法。
        methods: {
            t: t,
            fmtDate: fmtDate,
            initials: initials,
            go: go,
            toggleTheme: toggleTheme,
            toggleLocale() {
                // ↓ 切换语言。
                setLocale(state.locale === "zh" ? "en" : "zh");
            },
            toggleNotif() {
                // ↓ 切换通知面板并关闭用户菜单。
                state.notifOpen = !state.notifOpen;
                state.userMenuOpen = false;
            },
            markAllRead() {
                // ↓ 标记已读。
                markAllRead();
                // ↓ 提示。
                toast(state.locale === "zh" ? "已全部标为已读" : "All announcements marked as read", "success");
            },
            openPalette() {
                // ↓ 打开命令面板。
                state.paletteOpen = true;
                // ↓ 关闭其它弹层。
                state.notifOpen = false;
                state.userMenuOpen = false;
            },
            onHashChange() {
                // ↓ 同步路由。
                state.route = location.hash.replace(/^#\/?/, "");
            },
            async init() {
                // ↓ 读取应用信息。
                try {
                    // ↓ 使用原生 fetch，避免 API 在初始化阶段处理 401 的逻辑。
                    const resp = await fetch("/api/info");
                    // ↓ 解析。
                    const data = await resp.json();
                    // ↓ 合并 app 与 runtime 字段。
                    state.info = Object.assign({}, data.app, data.runtime || {});
                    // ↓ 应用主题色。
                    applyAccent(data.app.accent);
                    // ↓ 设置标题。
                    document.title = (state.locale === "zh" ? data.app.title_zh : data.app.title_en) + " · AI Practice";
                } catch (err) {
                    // ↓ 记录启动错误。
                    state.bootError = t("boot.failed");
                    // ↓ 标记完成，让界面显示错误而不是一直转圈。
                    state.ready = true;
                    // ↓ 返回。
                    return;
                }
                // ↓ 恢复主题与语言。
                applyTheme(state.theme);
                // ↓ 语言。
                setLocale(state.locale);
                // ↓ 有令牌则恢复会话。
                if (state.token) {
                    // ↓ 拉取用户。
                    await bootstrapUser();
                }
                // ↓ 修正路由。
                if (!state.route) {
                    // ↓ 跳默认页。
                    goDefault();
                } else {
                    // ↓ 检查权限。
                    const views = allViews();
                    // ↓ 当前视图。
                    const view = views.find(function (v) {
                        return v.key === state.route;
                    });
                    // ↓ 无权限或不存在则回默认。
                    if (!view || !canAccess(view)) goDefault();
                }
                // ↓ 标记就绪。
                state.ready = true;
            },
            async logout() {
                // ↓ 调用注销接口（失败也继续清理本地）。
                try {
                    await API.post("/api/auth/logout", {});
                } catch (err) {
                    // ↓ 忽略。
                }
                // ↓ 清理。
                clearSession(true);
                // ↓ 关闭菜单。
                state.userMenuOpen = false;
                // ↓ 回到登录页（无需路由）。
                state.route = "";
            },
        },
    };

    /* ------------------------------------------------------------------
       十八、创建应用并注册全局组件
       ------------------------------------------------------------------ */
    const app = createApp(App);
    // ↓ 注册图标组件：所有模板都可直接使用 <Icon name="...">。
    app.component("Icon", Icon);
    // ↓ 注册外壳组件。
    app.component("LoginView", LoginView);
    app.component("ToastHost", ToastHost);
    app.component("ConfirmDialog", ConfirmDialog);
    app.component("CommandPalette", CommandPalette);
    // ↓ 注册管理端组件，供 App 模板动态解析（虽然通过 component 对象渲染，注册后也便于项目页面复用）。
    app.component("AdminUsers", AdminUsers);
    app.component("AdminAnnouncements", AdminAnnouncements);
    app.component("AdminAudit", AdminAudit);
    app.component("AdminSystem", AdminSystem);
    app.component("AdminData", AdminData);
    app.component("ProfileView", ProfileView);

    // ↓ 全局键盘快捷键：Ctrl/Cmd+K 打开命令面板，Esc 关闭。
    window.addEventListener("keydown", function (event) {
        // ↓ 组合键。
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
            // ↓ 阻止浏览器默认搜索。
            event.preventDefault();
            // ↓ 切换面板。
            state.paletteOpen = !state.paletteOpen;
        }
        // ↓ Esc 关闭所有浮层。
        if (event.key === "Escape") {
            // ↓ 命令面板。
            state.paletteOpen = false;
            // ↓ 通知。
            state.notifOpen = false;
            // ↓ 用户菜单。
            state.userMenuOpen = false;
        }
    });

    // ↓ 暴露给项目页面的公共 API：页面组件可以用 window.AIP 调用。
    window.AIP = {
        api: API,
        state: state,
        t: t,
        toast: toast,
        confirm: confirmDialog,
        chart: makeChart,
        fmtDate: fmtDate,
        fmtNum: fmtNum,
        initials: initials,
        icons: ICONS,
        go: go,
        copy: copyText,
        fileUrl: function (storedName) {
            // ↓ 返回带令牌的图片地址，方便 <img> 直接预览上传文件。
            return "/api/files/" + encodeURIComponent(storedName) + "?token=" + encodeURIComponent(state.token);
        },
        accent: function () {
            // ↓ 返回当前主题色，供图表使用。
            return getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#4f46e5";
        },
    };

    // ↓ 挂载到 #app。
    app.mount("#app");
})();
