/* ==========================================================================
   pages.js —— 项目页面注册文件（脚手架占位版本）

   约定：
   window.ProjectPages = {
     home: "dashboard",                  // 登录后的默认视图 key
     views: [                            // 视图列表，按顺序显示在侧边栏
       { key, icon, label: { en, zh }, roles: ["user","admin"], component }
     ],
     i18n: { en: {...}, zh: {...} }      // 项目自定义文案
   }

   业务页面通过 window.AIP 调用平台能力：
   - AIP.api.get/post/patch/del/upload/download
   - AIP.state（当前用户、语言、主题）
   - AIP.t(key) 翻译
   - AIP.toast(message, type) 提示
   - AIP.confirm(title, message) 确认对话框
   - AIP.chart(element, option) 初始化 ECharts
   ========================================================================== */

(function () {
    "use strict"; // ↑ 严格模式，尽早暴露拼写错误。

    // ↓ 占位仪表盘组件：验证平台渲染与接口连通性。
    const Dashboard = {
        // ↓ 组件名。
        name: "TemplateDashboard",
        // ↓ 模板。
        template: `
      <div class="page">
        <div class="page-head">
          <div>
            <h1 class="page-title">{{ title }}</h1>
            <p class="page-sub">{{ subtitle }}</p>
          </div>
        </div>
        <div class="grid grid-3">
          <div class="card stat-card">
            <div class="stat-label">Status</div>
            <div class="stat-value" style="font-size:20px;">Ready</div>
            <div class="stat-foot">Platform template is running.</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">User</div>
            <div class="stat-value" style="font-size:20px;">{{ AIP.state.user?.display_name }}</div>
            <div class="stat-foot">Signed in locally.</div>
          </div>
          <div class="card stat-card">
            <div class="stat-label">Port</div>
            <div class="stat-value" style="font-size:20px;">{{ AIP.state.info?.port }}</div>
            <div class="stat-foot">Desktop and web share this port.</div>
          </div>
        </div>
        <section class="card mt-16">
          <div class="card-head"><div class="card-title">Next step</div></div>
          <div class="card-body">
            <p class="muted">Replace <span class="mono">app/domain.py</span> and <span class="mono">frontend/pages/pages.js</span> with the project-specific logic and views.</p>
          </div>
        </section>
      </div>
    `,
        // ↓ 数据。
        data() {
            return {AIP: window.AIP};
        },
        // ↓ 计算属性。
        computed: {
            title() {
                // ↓ 按语言显示标题。
                const info = window.AIP.state.info || {};
                return window.AIP.state.locale === "zh" ? info.title_zh : info.title_en;
            },
            subtitle() {
                // ↓ 按语言显示副标题。
                const info = window.AIP.state.info || {};
                return window.AIP.state.locale === "zh" ? info.tagline_zh : info.tagline_en;
            },
        },
    };

    // ↓ 注册页面。
    window.ProjectPages = {
        home: "dashboard",
        views: [
            {
                key: "dashboard",
                icon: "grid",
                label: {en: "Dashboard", zh: "仪表盘"},
                roles: ["user", "admin"],
                component: Dashboard
            },
        ],
        i18n: {en: {}, zh: {}},
    };
})();
