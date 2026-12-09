// ui.js —— 30 个应用共用的前端工具库（无第三方依赖，纯浏览器 API）。
//
// 提供四类能力：
// 1. API：统一附加 Bearer 令牌、解析 JSON、把错误转成可读提示、401 时自动登出；
// 2. 交互：toast 轻提示、modal 弹窗、confirm 确认框、prompt 输入框；
// 3. 可视化：折线图 / 柱状图 / 环形图 / 散点图 / 热力图，全部返回 SVG 字符串，配合 v-html 使用；
// 4. 工具：日期格式化、数字格式化、下载、复制、防抖。
//
// 为什么不用 ECharts / Chart.js：它们体积大且需要额外打包；教学演示的图表用几十行 SVG 就能画好，
// 还能让“每个数据点为什么这样画”一目了然。

(function () {                                                                   // IIFE：避免污染全局作用域
    "use strict";                                                                  // 严格模式，提前暴露常见错误

    const TOKEN_KEY = "ai101.token";                                               // localStorage 中令牌的键名
    const LANG_KEY = "ai101.lang";                                                 // 语言偏好键名
    const THEME_KEY = "ai101.theme";                                               // 主题偏好键名

    const UI = {};                                                                 // 全局工具对象

    // ---------------------------------------------------------------- 本地存储
    UI.getToken = function () {                                                    // 读取令牌
        try {                                                                        // localStorage 可能被隐私模式禁用
            return localStorage.getItem(TOKEN_KEY) || "";                              // 返回字符串
        } catch (e) {                                                                // 读取失败
            return "";                                                                 // 返回空
        }
    };

    UI.setToken = function (token) {                                               // 保存令牌
        try {                                                                        // 可能抛异常
            if (token) {                                                               // 有令牌
                localStorage.setItem(TOKEN_KEY, token);                                  // 写入
            } else {                                                                   // 无令牌
                localStorage.removeItem(TOKEN_KEY);                                      // 删除
            }
        } catch (e) { /* 忽略存储失败，保证功能不中断 */
        }                             // 静默
    };

    UI.getLang = function (fallback) {                                             // 读取语言偏好
        try {                                                                        // 容错
            return localStorage.getItem(LANG_KEY) || fallback || "en";                 // 默认英文（课程要求）
        } catch (e) {                                                                // 失败
            return fallback || "en";                                                   // 返回默认
        }
    };

    UI.setLang = function (lang) {                                                 // 保存语言偏好
        try {
            localStorage.setItem(LANG_KEY, lang);
        } catch (e) { /* 忽略 */
        }        // 容错写入
    };

    UI.getTheme = function () {                                                    // 读取主题偏好
        try {
            return localStorage.getItem(THEME_KEY) || "dark";
        } catch (e) {
            return "dark";
        }  // 默认深色
    };

    UI.setTheme = function (theme) {                                               // 应用主题
        document.documentElement.setAttribute("data-theme", theme === "light" ? "light" : "dark");  // 写到 html 属性
        try {
            localStorage.setItem(THEME_KEY, theme);
        } catch (e) { /* 忽略 */
        }     // 记住选择
    };

    // ------------------------------------------------------------------- API
    UI.onUnauthorized = null;                                                      // 401 回调，由 app.js 注入

    UI.request = async function (path, options) {                                  // 通用请求
        const opts = options || {};                                                  // 允许省略参数
        const headers = Object.assign({"Content-Type": "application/json"}, opts.headers || {});  // 默认 JSON 头
        const token = UI.getToken();                                                 // 取令牌
        if (token) {                                                                 // 已登录
            headers.Authorization = "Bearer " + token;                                 // 附加 Bearer
        }
        const init = {                                                               // fetch 配置
            method: opts.method || "GET",                                              // 默认 GET
            headers: headers,                                                          // 请求头
            credentials: "same-origin",                                                // 携带同源 Cookie
        };
        if (opts.body !== undefined && opts.body !== null) {                         // 有请求体
            init.body = typeof opts.body === "string" ? opts.body : JSON.stringify(opts.body);  // 自动序列化
        }
        let resp;                                                                    // 响应对象
        try {                                                                        // 网络层可能失败
            resp = await fetch(path, init);                                            // 发起请求
        } catch (e) {                                                                // 断网或后端未启动
            throw new Error("Network error: " + e.message);                            // 转成可读异常
        }
        const text = await resp.text();                                              // 先读文本，兼容非 JSON
        let data = null;                                                             // 解析结果
        try {                                                                        // 尝试解析 JSON
            data = text ? JSON.parse(text) : null;                                     // 空响应记 null
        } catch (e) {                                                                // 非 JSON
            data = {ok: false, error: text || ("HTTP " + resp.status)};              // 包装成统一结构
        }
        if (resp.status === 401) {                                                   // 未登录 / 过期
            UI.setToken("");                                                           // 清掉本地令牌
            if (typeof UI.onUnauthorized === "function") {                             // 有回调
                UI.onUnauthorized();                                                     // 通知应用回到登录页
            }
            throw new Error((data && data.error) || "Session expired");                // 抛出可读错误
        }
        if (!resp.ok || (data && data.ok === false)) {                               // 业务或 HTTP 失败
            const msg = (data && (data.error || data.message)) || ("HTTP " + resp.status);  // 取错误信息
            const err = new Error(msg);                                                // 构造 Error
            err.status = resp.status;                                                  // 附带状态码
            err.data = data;                                                           // 附带原始数据
            throw err;                                                                 // 抛出
        }
        return data && Object.prototype.hasOwnProperty.call(data, "data") ? data.data : data;  // 解包 {ok,data}
    };

    UI.get = function (path) {
        return UI.request(path, {method: "GET"});
    };        // GET 简写
    UI.post = function (path, body) {
        return UI.request(path, {method: "POST", body: body});
    };  // POST 简写
    UI.patch = function (path, body) {
        return UI.request(path, {method: "PATCH", body: body});
    };  // PATCH
    UI.del = function (path) {
        return UI.request(path, {method: "DELETE"});
    };     // DELETE

    // ----------------------------------------------------------------- 轻提示
    UI.toast = function (message, type) {                                           // 弹出提示
        let wrap = document.querySelector(".toast-wrap");                            // 查找容器
        if (!wrap) {                                                                 // 首次调用
            wrap = document.createElement("div");                                      // 创建容器
            wrap.className = "toast-wrap";                                             // 样式类
            document.body.appendChild(wrap);                                           // 挂到 body
        }
        const el = document.createElement("div");                                    // 提示元素
        el.className = "toast " + (type || "");                                      // 类型类名
        el.textContent = String(message);                                            // 纯文本，防 XSS
        wrap.appendChild(el);                                                        // 加入容器
        setTimeout(function () {                                                     // 3.2 秒后移除
            el.style.opacity = "0";                                                    // 淡出
            el.style.transition = "opacity .25s ease";                                 // 过渡
            setTimeout(function () {
                el.remove();
            }, 260);                             // 动画结束删除
        }, 3200);                                                                    // 停留时间
    };

    // ------------------------------------------------------------------- 弹窗
    UI.modal = function (config) {                                                  // 通用弹窗，返回 Promise
        const cfg = config || {};                                                    // 容错
        return new Promise(function (resolve) {                                      // 用 Promise 串起交互
            const mask = document.createElement("div");                                // 遮罩
            mask.className = "modal-mask";                                             // 样式
            const box = document.createElement("div");                                 // 弹窗主体
            box.className = "modal" + (cfg.wide ? " wide" : "");                       // 可选宽版
            const title = document.createElement("h3");                                // 标题
            title.textContent = cfg.title || "";                                       // 纯文本
            const body = document.createElement("div");                                // 正文
            body.className = "body";                                                   // 样式
            body.innerHTML = cfg.html || "";                                           // 允许富文本（调用方保证安全）
            const foot = document.createElement("div");                                // 底部按钮区
            foot.className = "foot";                                                   // 样式
            const actions = cfg.actions || [{id: "close", label: "Close", kind: "ghost"}];  // 默认关闭按钮
            function close(value) {                                                    // 关闭函数
                mask.remove();                                                           // 移除遮罩
                document.removeEventListener("keydown", onKey);                          // 解绑键盘
                resolve(value);                                                          // 返回结果
            }

            actions.forEach(function (action) {                                        // 渲染按钮
                const btn = document.createElement("button");                            // 按钮
                btn.className = "btn " + (action.kind || "");                            // 样式
                btn.textContent = action.label;                                          // 文案
                btn.onclick = function () {                                              // 点击
                    if (typeof action.onClick === "function") {                            // 自定义处理
                        const result = action.onClick(box);                                  // 调用
                        if (result === false) {
                            return;
                        }                                    // 返回 false 表示不关闭
                    }
                    close(action.id);                                                      // 关闭并返回 id
                };
                foot.appendChild(btn);                                                    // 加入底部
            });

            function onKey(e) {                                                        // ESC 关闭
                if (e.key === "Escape") {
                    close("escape");
                }                             // 关闭
            }

            document.addEventListener("keydown", onKey);                               // 绑定键盘
            mask.onclick = function (e) {                                              // 点击遮罩关闭
                if (e.target === mask) {
                    close("mask");
                }                                // 只在点遮罩本身时关闭
            };
            box.appendChild(title);                                                    // 组装
            box.appendChild(body);                                                     // 组装
            box.appendChild(foot);                                                     // 组装
            mask.appendChild(box);                                                     // 组装
            document.body.appendChild(mask);                                           // 挂载
            if (cfg.onMount) {
                cfg.onMount(box, close);
            }                              // 挂载回调，便于绑定输入
        });
    };

    UI.confirm = function (title, text, okLabel) {                                  // 确认框
        return UI.modal({                                                            // 复用弹窗
            title: title,                                                              // 标题
            html: '<p style="margin:0">' + UI.escape(text || "") + "</p>",             // 正文（转义）
            actions: [                                                                 // 两个按钮
                {id: "cancel", label: "Cancel", kind: "ghost"},                         // 取消
                {id: "ok", label: okLabel || "Confirm", kind: "primary"},               // 确认
            ],
        }).then(function (id) {
            return id === "ok";
        });                              // 转成布尔
    };

    UI.prompt = function (title, label, defaultValue) {                             // 输入框
        let value = null;                                                             // 保存用户输入
        return UI.modal({                                                             // 复用弹窗
            title: title,                                                              // 标题
            html: '<div class="field"><label class="label">' + UI.escape(label || "") + '</label>' +
                '<input class="input" id="ui-prompt-input" value="' + UI.escape(defaultValue || "") + '" /></div>',  // 输入框
            actions: [                                                                 // 按钮
                {id: "cancel", label: "Cancel", kind: "ghost"},                         // 取消
                {
                    id: "ok", label: "OK", kind: "primary",                                 // 确认
                    onClick: function (box) {                                              // 读取输入
                        const input = box.querySelector("#ui-prompt-input");                  // 找输入框
                        value = input ? input.value : "";                                    // 保存输入值
                    },
                },
            ],
            onMount: function (box) {                                                  // 自动聚焦
                const input = box.querySelector("#ui-prompt-input");                     // 找输入框
                if (input) {
                    input.focus();
                    input.select();
                }                            // 聚焦并全选
            },
        }).then(function (id) {
            return id === "ok" ? value : null;
        });               // 取消返回 null
    };

    // --------------------------------------------------------------- 图表工具
    UI.escape = function (value) {                                                  // HTML 转义，防 XSS
        return String(value === undefined || value === null ? "" : value)             // 统一字符串
            .replace(/&/g, "&amp;")                                                    // & 先转
            .replace(/</g, "&lt;")                                                     // 小于号
            .replace(/>/g, "&gt;")                                                     // 大于号
            .replace(/"/g, "&quot;")                                                   // 双引号
            .replace(/'/g, "&#39;");                                                   // 单引号
    };

    function niceRange(values) {                                                    // 计算好看的坐标范围
        let min = Math.min.apply(null, values);                                       // 最小值
        let max = Math.max.apply(null, values);                                       // 最大值
        if (!isFinite(min) || !isFinite(max)) {
            min = 0;
            max = 1;
        }                    // 防 NaN
        if (min === max) {
            min -= 1;
            max += 1;
        }                                      // 常数序列
        const pad = (max - min) * 0.1;                                                // 上下留 10%
        return {min: min - pad, max: max + pad};                                    // 返回范围
    }

    UI.lineChart = function (points, opts) {                                        // 折线图
        const o = opts || {};                                                        // 配置
        const w = o.width || 640;                                                    // 宽
        const h = o.height || 220;                                                   // 高
        const padL = 42, padR = 12, padT = 12, padB = 26;                            // 内边距
        const vals = points.map(function (p) {
            return Number(p) || 0;
        });             // 数值数组
        if (!vals.length) {
            vals.push(0);
        }                                           // 空数据兜底
        const range = niceRange(vals);                                               // 坐标范围
        const innerW = w - padL - padR;                                              // 绘图区宽
        const innerH = h - padT - padB;                                              // 绘图区高
        const n = vals.length;                                                       // 点数
        const xAt = function (i) {
            return padL + (n <= 1 ? innerW / 2 : (innerW * i) / (n - 1));
        };  // x 坐标
        const yAt = function (v) {
            return padT + innerH - ((v - range.min) / (range.max - range.min)) * innerH;
        };  // y 坐标
        const pts = vals.map(function (v, i) {
            return xAt(i).toFixed(2) + "," + yAt(v).toFixed(2);
        });  // 点串
        let grid = "";                                                                // 网格线
        for (let g = 0; g <= 4; g++) {                                                // 五条水平线
            const y = padT + (innerH * g) / 4;                                          // 位置
            const val = range.max - ((range.max - range.min) * g) / 4;                   // 对应值
            grid += '<line class="grid-line" x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (w - padR) + '" y2="' + y.toFixed(1) + '"/>';  // 线
            grid += '<text x="' + (padL - 6) + '" y="' + (y + 3).toFixed(1) + '" text-anchor="end">' + UI.fmt(val, o.decimals === undefined ? 1 : o.decimals) + "</text>";  // 刻度
        }
        const area = pts.length > 1                                                      // 面积路径
            ? '<polygon class="area" points="' + xAt(0).toFixed(2) + "," + (padT + innerH) + " " + pts.join(" ") + " " + xAt(n - 1).toFixed(2) + "," + (padT + innerH) + '"/>'
            : "";                                                                          // 单点不画面积
        const dots = vals.map(function (v, i) {                                          // 数据点
            return '<circle class="point" cx="' + xAt(i).toFixed(2) + '" cy="' + yAt(v).toFixed(2) + '" r="2.6"><title>' + UI.escape(o.labels && o.labels[i] ? o.labels[i] : ("#" + (i + 1))) + ": " + UI.fmt(v, 2) + "</title></circle>";  // 带原生 tooltip
        }).join("");                                                                     // 拼接
        let xLabels = "";                                                               // x 轴标签
        if (o.labels && o.labels.length) {                                              // 有标签
            const step = Math.max(1, Math.ceil(n / 7));                                   // 最多显示约 7 个
            o.labels.forEach(function (lab, i) {                                          // 遍历
                if (i % step !== 0 && i !== n - 1) {
                    return;
                }                              // 稀疏显示
                xLabels += '<text x="' + xAt(i).toFixed(2) + '" y="' + (h - 8) + '" text-anchor="middle">' + UI.escape(lab) + "</text>";  // 标签
            });
        }
        return '<svg class="chart" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" role="img">'  // SVG 开始
            + grid                                                                        // 网格
            + '<line class="axis" x1="' + padL + '" y1="' + (padT + innerH) + '" x2="' + (w - padR) + '" y2="' + (padT + innerH) + '"/>'  // x 轴
            + area                                                                        // 面积
            + '<polyline class="series" points="' + pts.join(" ") + '"/>'                  // 折线
            + dots                                                                        // 点
            + xLabels                                                                     // x 标签
            + "</svg>";                                                                   // 结束
    };

    UI.barChart = function (items, opts) {                                          // 柱状图
        const o = opts || {};                                                        // 配置
        const w = o.width || 640;                                                    // 宽
        const h = o.height || 220;                                                   // 高
        const padL = 42, padR = 12, padT = 12, padB = 32;                            // 内边距
        const values = items.map(function (it) {
            return Number(it.value) || 0;
        });    // 数值
        if (!values.length) {
            values.push(0);
        }                                       // 兜底
        const range = {min: 0, max: Math.max.apply(null, values) * 1.12 || 1};      // 从 0 开始
        const innerW = w - padL - padR;                                              // 绘图宽
        const innerH = h - padT - padB;                                              // 绘图高
        const bw = innerW / Math.max(1, items.length);                               // 每根柱宽
        let grid = "";                                                                // 网格
        for (let g = 0; g <= 4; g++) {                                                // 水平线
            const y = padT + (innerH * g) / 4;                                          // 位置
            grid += '<line class="grid-line" x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (w - padR) + '" y2="' + y.toFixed(1) + '"/>';  // 线
            grid += '<text x="' + (padL - 6) + '" y="' + (y + 3).toFixed(1) + '" text-anchor="end">' + UI.fmt(range.max * (1 - g / 4), 0) + "</text>";  // 刻度
        }
        let bars = "";                                                                // 柱子
        items.forEach(function (it, i) {                                              // 遍历
            const v = Number(it.value) || 0;                                            // 数值
            const bh = (v / range.max) * innerH;                                        // 柱高
            const x = padL + bw * i + bw * 0.18;                                        // x
            const y = padT + innerH - bh;                                               // y
            const color = it.color || "";                                               // 自定义颜色
            bars += '<rect class="bar-rect" x="' + x.toFixed(2) + '" y="' + y.toFixed(2) + '" width="' + (bw * 0.64).toFixed(2) + '" height="' + Math.max(0, bh).toFixed(2) + '" rx="3"' + (color ? ' style="fill:' + color + '"' : "") + '><title>' + UI.escape(it.label) + ": " + UI.fmt(v, 2) + "</title></rect>";  // 柱子
            bars += '<text x="' + (x + bw * 0.32).toFixed(2) + '" y="' + (h - 10) + '" text-anchor="middle">' + UI.escape(String(it.label).slice(0, 8)) + "</text>";  // 标签
        });
        return '<svg class="chart" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" role="img">' + grid
            + '<line class="axis" x1="' + padL + '" y1="' + (padT + innerH) + '" x2="' + (w - padR) + '" y2="' + (padT + innerH) + '"/>'
            + bars + "</svg>";                                                           // 返回 SVG
    };

    UI.donut = function (value, opts) {                                             // 环形进度图
        const o = opts || {};                                                        // 配置
        const size = o.size || 140;                                                  // 尺寸
        const stroke = o.stroke || 12;                                               // 线宽
        const pct = Math.max(0, Math.min(1, Number(value) || 0));                     // 0~1
        const r = (size - stroke) / 2;                                               // 半径
        const c = 2 * Math.PI * r;                                                   // 周长
        const offset = c * (1 - pct);                                                // 剩余长度
        const color = o.color || "var(--accent)";                                    // 颜色
        return '<svg width="' + size + '" height="' + size + '" viewBox="0 0 ' + size + " " + size + '" role="img">'
            + '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="var(--surface-3)" stroke-width="' + stroke + '"/>'
            + '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="' + color + '" stroke-width="' + stroke + '" stroke-linecap="round" stroke-dasharray="' + c.toFixed(2) + '" stroke-dashoffset="' + offset.toFixed(2) + '" transform="rotate(-90 ' + size / 2 + " " + size / 2 + ')"/>'
            + '<text x="' + size / 2 + '" y="' + (size / 2 + 4) + '" text-anchor="middle" style="fill:var(--text);font-size:18px;font-weight:700">' + Math.round(pct * 100) + "%</text>"
            + "</svg>";                                                                 // 返回
    };

    UI.scatter = function (points, opts) {                                          // 散点图
        const o = opts || {};                                                        // 配置
        const w = o.width || 640;                                                    // 宽
        const h = o.height || 260;                                                   // 高
        const pad = 34;                                                              // 内边距
        if (!points.length) {
            points = [{x: 0, y: 0}];
        }                            // 兜底
        const xs = points.map(function (p) {
            return Number(p.x) || 0;
        });             // x 值
        const ys = points.map(function (p) {
            return Number(p.y) || 0;
        });             // y 值
        const rx = niceRange(xs);                                                     // x 范围
        const ry = niceRange(ys);                                                     // y 范围
        const px = function (v) {
            return pad + ((v - rx.min) / (rx.max - rx.min)) * (w - pad * 2);
        };  // x 映射
        const py = function (v) {
            return h - pad - ((v - ry.min) / (ry.max - ry.min)) * (h - pad * 2);
        };  // y 映射
        let dots = "";                                                                // 点
        points.forEach(function (p, i) {                                              // 遍历
            const color = p.color || "var(--accent)";                                   // 颜色
            dots += '<circle cx="' + px(p.x).toFixed(2) + '" cy="' + py(p.y).toFixed(2) + '" r="' + (p.r || 4) + '" fill="' + color + '" opacity="0.82"><title>' + UI.escape(p.label || ("#" + (i + 1))) + "</title></circle>";  // 点
        });
        return '<svg class="chart" viewBox="0 0 ' + w + " " + h + '" role="img">'
            + '<line class="axis" x1="' + pad + '" y1="' + (h - pad) + '" x2="' + (w - pad) + '" y2="' + (h - pad) + '"/>'
            + '<line class="axis" x1="' + pad + '" y1="' + pad + '" x2="' + pad + '" y2="' + (h - pad) + '"/>'
            + dots + "</svg>";                                                           // 返回
    };

    UI.heatmap = function (matrix, opts) {                                          // 热力图（混淆矩阵等）
        const o = opts || {};                                                        // 配置
        const rows = matrix.length;                                                  // 行数
        const cols = rows ? matrix[0].length : 0;                                    // 列数
        if (!rows || !cols) {
            return '<div class="empty">No data</div>';
        }            // 空数据
        const cell = o.cell || 44;                                                   // 格子尺寸
        const pad = 26;                                                              // 左侧标签空间
        const max = Math.max.apply(null, matrix.map(function (r) {
            return Math.max.apply(null, r);
        })) || 1;  // 最大值
        let out = '<svg class="chart" viewBox="0 0 ' + (pad + cols * cell + 8) + " " + (rows * cell + 8) + '" role="img">';  // SVG
        matrix.forEach(function (row, i) {                                            // 行
            row.forEach(function (v, j) {                                               // 列
                const alpha = 0.12 + 0.75 * (v / max);                                    // 透明度映射
                out += '<rect x="' + (pad + j * cell) + '" y="' + (i * cell + 4) + '" width="' + (cell - 3) + '" height="' + (cell - 3) + '" rx="4" fill="var(--accent)" opacity="' + alpha.toFixed(2) + '"><title>' + v + "</title></rect>";  // 格子
                out += '<text x="' + (pad + j * cell + cell / 2 - 1) + '" y="' + (i * cell + 4 + cell / 2 + 4) + '" text-anchor="middle" style="fill:var(--text)">' + v + "</text>";  // 数字
            });
            out += '<text x="' + (pad - 6) + '" y="' + (i * cell + 4 + cell / 2 + 4) + '" text-anchor="end">' + UI.escape((o.labels && o.labels[i]) || i) + "</text>";  // 行标签
        });
        out += "</svg>";                                                              // 结束
        return out;                                                                   // 返回
    };

    // --------------------------------------------------------------- 格式化
    UI.fmt = function (value, decimals) {                                           // 数字格式化
        const d = decimals === undefined ? 2 : decimals;                              // 默认两位小数
        const num = Number(value);                                                    // 转数字
        if (!isFinite(num)) {
            return "-";
        }                                           // 非数字
        return num.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});  // 千分位
    };

    UI.pct = function (value, decimals) {                                           // 百分比
        const num = Number(value) || 0;                                               // 转数字
        return (num * 100).toFixed(decimals === undefined ? 1 : decimals) + "%";      // 乘 100
    };

    UI.fmtDate = function (text) {                                                  // 日期显示
        if (!text) {
            return "-";
        }                                                    // 空值
        const s = String(text);                                                       // 转字符串
        return s.length > 16 ? s.slice(0, 16) : s;                                    // 截到分钟
    };

    UI.relTime = function (text) {                                                  // 相对时间
        const t = new Date(String(text).replace(" ", "T"));                           // 兼容空格分隔
        if (isNaN(t.getTime())) {
            return text || "-";
        }                              // 解析失败原样返回
        const diff = (Date.now() - t.getTime()) / 1000;                               // 秒差
        if (diff < 60) {
            return "just now";
        }                                         // 一分钟内
        if (diff < 3600) {
            return Math.floor(diff / 60) + " min ago";
        }               // 分钟
        if (diff < 86400) {
            return Math.floor(diff / 3600) + " h ago";
        }              // 小时
        return Math.floor(diff / 86400) + " d ago";                                   // 天
    };

    UI.clamp = function (value, min, max) {                                         // 数值夹取
        return Math.min(max, Math.max(min, Number(value) || 0));                      // 返回区间内
    };

    UI.copy = async function (text) {                                               // 复制到剪贴板
        try {                                                                         // 优先 Clipboard API
            await navigator.clipboard.writeText(String(text));                          // 写入
            UI.toast("Copied", "ok");                                                   // 提示
            return true;                                                                // 成功
        } catch (e) {                                                                 // 旧浏览器
            const ta = document.createElement("textarea");                              // 临时文本域
            ta.value = String(text);                                                    // 赋值
            document.body.appendChild(ta);                                              // 挂载
            ta.select();                                                                // 选中
            try {
                document.execCommand("copy");
            } catch (err) { /* 忽略 */
            }            // 复制
            ta.remove();                                                                // 移除
            UI.toast("Copied", "ok");                                                   // 提示
            return true;                                                                // 成功
        }
    };

    UI.download = function (filename, content, mime) {                              // 下载文本文件
        const blob = new Blob(["\ufeff", content], {type: (mime || "text/plain") + ";charset=utf-8"});  // BOM 兼容 Excel
        const url = URL.createObjectURL(blob);                                        // 临时 URL
        const a = document.createElement("a");                                        // 链接
        a.href = url;                                                                 // 地址
        a.download = filename;                                                        // 文件名
        document.body.appendChild(a);                                                 // 挂载
        a.click();                                                                    // 触发
        a.remove();                                                                   // 移除
        setTimeout(function () {
            URL.revokeObjectURL(url);
        }, 800);                   // 延迟释放
    };

    UI.debounce = function (fn, wait) {                                             // 防抖
        let timer = null;                                                             // 计时器
        return function () {                                                          // 返回包装函数
            const args = arguments;                                                     // 保存参数
            const ctx = this;                                                           // 保存 this
            clearTimeout(timer);                                                        // 取消上一次
            timer = setTimeout(function () {
                fn.apply(ctx, args);
            }, wait || 300);      // 延迟执行
        };
    };

    UI.uid = function () {                                                          // 生成短 id
        return Math.random().toString(36).slice(2, 10);                               // 随机 base36
    };

    UI.initials = function (name) {                                                 // 取姓名首字母
        const s = String(name || "?").trim();                                         // 去空白
        if (!s) {
            return "?";
        }                                                       // 空
        return s.slice(0, 1).toUpperCase();                                           // 首字符
    };

    window.UI = UI;                                                                 // 暴露到全局，供 app.js 与 Vue 模板使用
})();                                                                             // IIFE 结束
