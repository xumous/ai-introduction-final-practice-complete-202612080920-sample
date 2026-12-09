// vision.js —— “AR 讲解员”的浏览器端视觉模块：示例图绘制 + 图像特征提取。
//
// 为什么把这两件事单独放一个文件：
// 1. 它们都是“纯函数式”的图像处理，与 Vue 的界面状态无关，单独放便于阅读与自测；
// 2. 特征提取的算法必须在前后端一致地可解释：这里算出来的 24 维直方图、亮度、边缘密度、
//    主色与 16×16 缩略图，就是后端 KNN 与卷积层的输入。
//
// 关键点：全程只用 Canvas 2D API，不加载任何外部图片，离线也能演示五个景点。

(function () {                                                                   // IIFE 隔离作用域
    "use strict";                                                                  // 严格模式

    const Vision = {};                                                             // 暴露到 window.Vision
    const SIZE = 320;                                                              // 画布边长（正方形，便于算直方图）

    Vision.SIZE = SIZE;                                                            // 供界面显示“图像尺寸”

    // ---------------------------------------------------------------- 颜色工具
    function clamp255(v) {                                                         // 把通道值夹到 0~255
        return Math.max(0, Math.min(255, Math.round(v)));                            // 返回整数
    }

    function shade(rgb, factor) {                                                  // 明暗调整：factor>0 提亮，<0 压暗
        if (factor >= 0) {                                                           // 提亮：向白色插值
            return [clamp255(rgb[0] + (255 - rgb[0]) * factor),
                clamp255(rgb[1] + (255 - rgb[1]) * factor),
                clamp255(rgb[2] + (255 - rgb[2]) * factor)];                        // 三通道一起插值
        }
        return [clamp255(rgb[0] * (1 + factor)),                                     // 压暗：乘系数
            clamp255(rgb[1] * (1 + factor)),
            clamp255(rgb[2] * (1 + factor))];                                    // 返回
    }

    function css(rgb) {                                                            // 转成 canvas 能用的颜色字符串
        return "rgb(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + ")";                  // 简单拼接
    }

    // ---------------------------------------------------------------- 示例图绘制
    // 每个景点用它的调色板画出“可辨认的轮廓”，这样特征向量才会落在该景点的模板附近。
    function drawPagoda(ctx, c) {                                                   // 雷峰塔：竖向多层塔身
        const g = ctx.createLinearGradient(0, 0, 0, SIZE);                            // 天空渐变
        g.addColorStop(0, css(shade(c, 0.16)));                                       // 上方略亮（保持金色调，不冲淡主色）
        g.addColorStop(1, css(shade(c, -0.26)));                                      // 下方更暗
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, SIZE, SIZE);                            // 铺满画布
        ctx.fillStyle = css(shade(c, 0.55));                                          // 夕阳
        ctx.beginPath();
        ctx.arc(SIZE * 0.78, SIZE * 0.18, SIZE * 0.08, 0, Math.PI * 2);
        ctx.fill();
        for (let i = 0; i < 5; i += 1) {                                              // 五层塔檐
            const y = SIZE * 0.26 + i * SIZE * 0.115;                                   // 每层纵坐标
            const w = SIZE * (0.46 - i * 0.062);                                        // 逐层收窄
            ctx.fillStyle = css(shade(c, -0.38 - i * 0.02));                            // 檐口深色
            ctx.fillRect(SIZE / 2 - w / 2, y, w, SIZE * 0.062);                         // 画出檐口
            ctx.fillStyle = css(shade(c, 0.16));                                        // 塔身亮面
            ctx.fillRect(SIZE / 2 - w * 0.28, y + SIZE * 0.062, w * 0.56, SIZE * 0.045);
        }
        ctx.fillStyle = css(shade(c, -0.5));                                          // 地面阴影
        ctx.fillRect(0, SIZE * 0.9, SIZE, SIZE * 0.1);                                // 底部色带
    }

    function drawTemple(ctx, c) {                                                    // 灵隐寺：山林 + 殿宇 + 灯笼
        const g = ctx.createLinearGradient(0, 0, SIZE, SIZE);                          // 斜向渐变
        g.addColorStop(0, css(shade(c, 0.12)));                                        // 左上山林
        g.addColorStop(1, css(shade(c, -0.3)));                                        // 右下院墙
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, SIZE, SIZE);                             // 铺底
        ctx.fillStyle = css(shade(c, -0.45));                                          // 屋顶
        ctx.beginPath();
        ctx.moveTo(SIZE * 0.16, SIZE * 0.44);
        ctx.lineTo(SIZE * 0.5, SIZE * 0.2);
        ctx.lineTo(SIZE * 0.84, SIZE * 0.44);
        ctx.closePath();
        ctx.fill();             // 三角屋顶
        ctx.fillStyle = css(shade(c, -0.2));                                           // 殿身
        ctx.fillRect(SIZE * 0.22, SIZE * 0.44, SIZE * 0.56, SIZE * 0.36);              // 矩形殿身
        ctx.fillStyle = css(shade(c, 0.45));                                           // 灯笼
        for (let i = 0; i < 3; i += 1) {                                               // 三盏灯
            ctx.beginPath();
            ctx.arc(SIZE * (0.32 + i * 0.18), SIZE * 0.62, SIZE * 0.032, 0, Math.PI * 2);
            ctx.fill();
        }
        ctx.fillStyle = css(shade(c, -0.55));                                          // 两侧树影
        ctx.beginPath();
        ctx.arc(SIZE * 0.12, SIZE * 0.36, SIZE * 0.13, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(SIZE * 0.9, SIZE * 0.4, SIZE * 0.15, 0, Math.PI * 2);
        ctx.fill();
    }

    function drawBridge(ctx, c) {                                                    // 断桥：天空 + 湖面 + 拱桥
        const sky = ctx.createLinearGradient(0, 0, 0, SIZE * 0.55);                     // 天空渐变
        sky.addColorStop(0, css(shade(c, 0.42)));                                       // 天空更亮
        sky.addColorStop(1, css(shade(c, 0.1)));                                        // 接近水面
        ctx.fillStyle = sky;
        ctx.fillRect(0, 0, SIZE, SIZE * 0.55);                      // 上半天空
        ctx.fillStyle = css(shade(c, -0.22));                                           // 湖水
        ctx.fillRect(0, SIZE * 0.55, SIZE, SIZE * 0.45);                                // 下半湖面
        ctx.strokeStyle = css(shade(c, 0.62));
        ctx.lineWidth = SIZE * 0.045;              // 桥体亮色
        ctx.beginPath();
        ctx.arc(SIZE * 0.5, SIZE * 0.72, SIZE * 0.26, Math.PI, 0);
        ctx.stroke();  // 拱形桥面
        ctx.strokeStyle = css(shade(c, -0.4));
        ctx.lineWidth = 3;                        // 栏杆
        for (let i = 0; i < 6; i += 1) {                                                 // 栏杆立柱
            const x = SIZE * (0.26 + i * 0.1);                                             // 横向位置
            ctx.beginPath();
            ctx.moveTo(x, SIZE * 0.46);
            ctx.lineTo(x, SIZE * 0.52);
            ctx.stroke();
        }
    }

    function drawTower(ctx, c) {                                                      // 六和塔：密集横向檐口
        ctx.fillStyle = css(shade(c, -0.15));
        ctx.fillRect(0, 0, SIZE, SIZE);            // 石色背景
        for (let i = 0; i < 8; i += 1) {                                                  // 八层檐口
            const y = SIZE * 0.14 + i * SIZE * 0.085;                                       // 纵向位置
            ctx.fillStyle = css(shade(c, -0.45));                                           // 深色檐线
            ctx.fillRect(SIZE * 0.24, y, SIZE * 0.52, SIZE * 0.03);                         // 横向长条
            ctx.fillStyle = css(shade(c, 0.22));                                            // 亮色墙面
            ctx.fillRect(SIZE * 0.3, y + SIZE * 0.03, SIZE * 0.4, SIZE * 0.05);             // 墙面
        }
        ctx.fillStyle = css(shade(c, -0.3));                                              // 塔基
        ctx.fillRect(SIZE * 0.18, SIZE * 0.84, SIZE * 0.64, SIZE * 0.1);                   // 底部
        ctx.fillStyle = css(shade(c, 0.35));                                               // 塔顶
        ctx.fillRect(SIZE * 0.46, SIZE * 0.08, SIZE * 0.08, SIZE * 0.08);                  // 塔刹
    }

    function drawShrine(ctx, c) {                                                        // 岳王庙：红墙 + 门洞 + 檐口
        ctx.fillStyle = css(c);
        ctx.fillRect(0, 0, SIZE, SIZE);                            // 红墙铺底
        ctx.fillStyle = css(shade(c, -0.5));                                               // 屋顶
        ctx.beginPath();
        ctx.moveTo(SIZE * 0.1, SIZE * 0.26);
        ctx.lineTo(SIZE * 0.5, SIZE * 0.1);
        ctx.lineTo(SIZE * 0.9, SIZE * 0.26);
        ctx.lineTo(SIZE * 0.9, SIZE * 0.32);
        ctx.lineTo(SIZE * 0.1, SIZE * 0.32);
        ctx.closePath();
        ctx.fill();                   // 梯形屋面
        ctx.fillStyle = css(shade(c, -0.62));                                              // 门洞
        ctx.fillRect(SIZE * 0.38, SIZE * 0.52, SIZE * 0.24, SIZE * 0.42);                   // 门
        ctx.fillStyle = css(shade(c, 0.28));                                               // 门框 / 立柱
        ctx.fillRect(SIZE * 0.3, SIZE * 0.46, SIZE * 0.045, SIZE * 0.48);                   // 左柱
        ctx.fillRect(SIZE * 0.66, SIZE * 0.46, SIZE * 0.045, SIZE * 0.48);                  // 右柱
    }

    Vision.drawSample = function (canvas, landmark) {                                     // 对外：在 canvas 上画示例图
        canvas.width = SIZE;                                                                // 固定宽度
        canvas.height = SIZE;                                                               // 固定高度
        const ctx = canvas.getContext("2d", {willReadFrequently: true});                   // 读取像素需要这个提示
        const palette = (landmark && landmark.palette) || [120, 120, 120];                   // 调色板兜底
        const texture = (landmark && landmark.texture) || "pagoda";                          // 纹理类型
        if (texture === "pagoda") {
            drawPagoda(ctx, palette);
        }                             // 塔
        else if (texture === "temple") {
            drawTemple(ctx, palette);
        }                        // 寺
        else if (texture === "bridge") {
            drawBridge(ctx, palette);
        }                        // 桥
        else if (texture === "tower") {
            drawTower(ctx, palette);
        }                          // 塔（横向檐）
        else {
            drawShrine(ctx, palette);
        }                                                  // 庙
        ctx.strokeStyle = "rgba(255,255,255,0.22)";                                         // 轻微高光框，模拟取景器
        ctx.lineWidth = 2;                                                                  // 线宽
        ctx.strokeRect(1, 1, SIZE - 2, SIZE - 2);                                            // 画外框
    };

    // ---------------------------------------------------------------- 特征提取
    Vision.extract = function (canvas) {                                                   // 对外：提取后端需要的特征
        const ctx = canvas.getContext("2d", {willReadFrequently: true});                    // 取上下文
        const width = canvas.width || SIZE;                                                   // 实际宽
        const height = canvas.height || SIZE;                                                 // 实际高
        const data = ctx.getImageData(0, 0, width, height).data;                              // RGBA 像素数组
        const hist = new Array(24).fill(0);                                                    // 24 桶颜色直方图
        let lumaSum = 0;                                                                       // 亮度累加
        const buckets = {};                                                                    // 主色量化统计
        const gray = new Float32Array(width * height);                                         // 灰度图，用于边缘检测与缩略图
        for (let i = 0, p = 0; i < data.length; i += 4, p += 1) {                              // 逐像素遍历
            const r = data[i], g = data[i + 1], b = data[i + 2];                                  // 三个通道
            hist[(r >> 5)] += 1;                                                                 // R：0~7 号桶
            hist[8 + (g >> 5)] += 1;                                                              // G：8~15 号桶
            hist[16 + (b >> 5)] += 1;                                                             // B：16~23 号桶
            const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;                                 // 感知亮度
            gray[p] = lum;                                                                         // 存灰度
            lumaSum += lum;                                                                        // 累加亮度
            const key = (r >> 4) + "-" + (g >> 4) + "-" + (b >> 4);                                // 4 位量化作主色键
            if (!buckets[key]) {
                buckets[key] = {n: 0, r: 0, g: 0, b: 0};
            }                      // 初始化桶
            buckets[key].n += 1;
            buckets[key].r += r;
            buckets[key].g += g;
            buckets[key].b += b;     // 累加
        }
        const pixels = width * height;                                                          // 像素总数
        const histogram = hist.map(function (v) {
            return v / pixels;
        });                          // 归一化直方图
        const brightness = lumaSum / pixels;                                                      // 平均亮度
        let best = null;                                                                          // 最多像素的颜色桶
        Object.keys(buckets).forEach(function (key) {                                              // 找主色
            const item = buckets[key];                                                              // 当前桶
            if (!best || item.n > best.n) {
                best = item;
            }                                          // 取最大
        });
        const dominant = best ? [Math.round(best.r / best.n), Math.round(best.g / best.n), Math.round(best.b / best.n)] : [0, 0, 0];  // 主色均值
        let edges = 0;                                                                            // 边缘像素计数
        let samples = 0;                                                                          // 参与统计的像素数
        for (let y = 0; y < height - 1; y += 2) {                                                  // 纵向抽样（步长 2 提速）
            for (let x = 0; x < width - 1; x += 2) {                                                 // 横向抽样
                const here = gray[y * width + x];                                                      // 当前灰度
                const right = gray[y * width + x + 1];                                                 // 右邻
                const down = gray[(y + 1) * width + x];                                                // 下邻
                if (Math.abs(here - right) + Math.abs(here - down) > 0.14) {
                    edges += 1;
                }               // 梯度超过阈值即算边缘
                samples += 1;                                                                            // 计数
            }
        }
        const edge_density = samples ? edges / samples : 0;                                          // 边缘密度
        const thumb = [];                                                                            // 16×16 灰度缩略图
        const block = Math.max(1, Math.floor(Math.min(width, height) / 16));                          // 每块像素边长
        for (let ty = 0; ty < 16; ty += 1) {                                                          // 16 行
            const row = [];                                                                             // 当前行
            for (let tx = 0; tx < 16; tx += 1) {                                                        // 16 列
                let sum = 0, count = 0;                                                                   // 块内累加
                for (let y = ty * block; y < (ty + 1) * block && y < height; y += 1) {                     // 块内纵向
                    for (let x = tx * block; x < (tx + 1) * block && x < width; x += 1) {                    // 块内横向
                        sum += gray[y * width + x];
                        count += 1;                                                // 累加
                    }
                }
                row.push(Number((sum / Math.max(1, count)).toFixed(3)));                                   // 块均值
            }
            thumb.push(row);                                                                             // 加入缩略图
        }
        return {                                                                                       // 返回后端契约
            histogram: histogram.map(function (v) {
                return Number(v.toFixed(5));
            }),                       // 24 维直方图
            brightness: Number(brightness.toFixed(4)),                                                    // 亮度
            edge_density: Number(edge_density.toFixed(4)),                                                // 边缘密度
            dominant: dominant,                                                                            // 主色
            thumb: thumb,                                                                                  // 16×16 灰度块
            width: width, height: height,                                                                  // 原始尺寸
        };
    };

    window.Vision = Vision;                                                                            // 挂到全局
})();                                                                                                 // IIFE 结束
