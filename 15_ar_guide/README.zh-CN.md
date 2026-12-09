# 历史景点 AR 讲解员 —— 《人工智能导论》期末实践（项目 15）

一个离线、中英双语的“对着景点听故事”应用：照片（或内置 canvas 示例图）在**浏览器端**被提取成
颜色与边缘特征，服务端用卷积演示 + 加权 KNN 识别景点，再返回 AR 风格信息层、故事、诗词与语音讲解。

- **后端**：Python 3.11+ / Flask，卷积与 KNN 全部用纯 Python 实现（不依赖 TensorFlow，运行期不联网）。
- **前端**：Vue 3（本地文件）、Canvas 2D 特征提取、手写 SVG 图表，默认英文，可切中文。
- **桌面 + 网页同一个 EXE**：监听 `0.0.0.0:17845` 并打开无边框 Edge/Chrome 窗口；关闭窗口后后端继续运行。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

登录页支持自助注册；管理员可创建、停用、重置密码、删除账号，最后一个管理员受保护。

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 仅网页服务
```

浏览器打开 <http://127.0.0.1:17845/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物 `dist\ARGuide.exe`。运行期数据（`data/app.db`、日志、浏览器配置）写在 EXE 旁；
目录只读时改用 `%LOCALAPPDATA%\AI101FinalPractice\ai101_15_ar_guide\`。

## 4. 功能说明

### AR 识别

- 五个内置示例由 canvas **现场绘制**：按各景点调色板与纹理画塔、寺、桥、塔、庙，
  不依赖任何图片文件，离线可用，且每个景点的色调与轮廓都不同。
- 可上传任意 JPG/PNG：同样绘制进 320×320 画布，**原图不上传**，只在本地处理。
- 浏览器端提取：24 桶 RGB 颜色直方图、亮度、边缘密度、主色、16×16 灰度缩略图。
- 服务端识别：三个 3×3 卷积核（vertical / horizontal / blob）→ `conv2d` → 2×2 `max_pool2d`
  → 7×7 特征图（界面画成热力图），再加 30 个模板向量的加权 KNN 与直方图余弦相似度。
  置信度 = 65% KNN 票数占比 + 35% 余弦相似度。
- 两条拒识规则而不是硬猜：置信度下限 45%，以及主色距离上限 120（RGB 欧氏距离，
  照片主色必须靠近某个景点的颜色签名）。
- AR 叠加：半透明玻璃信息层（年代、名称、位置、首句诗）、扫描线动画、识别耗时。

### 景点图鉴

- 五个景点的故事、诗词（含作者）、三条典故、讲解词，全部中英双语。
- `speechSynthesis` 朗读：整段讲解与弹窗内单独朗读。

### 历史 / 设置 / 管理端

- 识别历史含置信度与低置信标记，可逐条删除。
- 修改密码、语言/主题切换、喂养反馈。
- 管理端：用户增删改查、审计日志 + CSV 导出、动作分布统计图。

## 5. AI 方法与代码位置（课程要求映射）

| 方法        | 代码位置                                                              | 输入 → 输出                                  |
|-----------|-------------------------------------------------------------------|------------------------------------------|
| 图像特征工程    | `web/vision.js` 的 `Vision.extract()`                              | canvas 像素 → 24 桶直方图、亮度、边缘密度、主色、16×16 缩略图 |
| 卷积 conv2d | `domain/engine.py` 的 `_conv_features()`（调用 `core.mini_ai.conv2d`） | 16×16 缩略图 + 3 个卷积核 → 14×14 特征图           |
| 最大池化      | `_conv_features()`（调用 `core.mini_ai.max_pool2d`）                  | 14×14 → 7×7（界面可视化）                       |
| KNN 分类    | `_build_gallery()` + `core.mini_ai.knn_predict`                   | 35 维向量 → 景点与加权近邻                         |
| 余弦相似度     | `recognize()` 中的 `core.ai_logic.cosine`                           | 直方图 vs 模板直方图 → 可解释证据                     |
| 拒识与校准     | `CONFIDENCE_FLOOR`、`PALETTE_GAP_LIMIT`                            | 得分 + 主色距离 → 接受或拒绝                        |

所有计算都在本地完成：不下载模型、不调用云端视觉 API、不上报数据。

## 6. 目录结构

```
15_ar_guide/
  app.py                  入口、META、演示账号
  core/                   共用基础设施（store、server 工厂、launcher、mini_ai、ai_logic）
  domain/engine.py        景点知识库、模板库、卷积/池化演示、KNN 与 Flask 蓝图 bp
  web/vision.js           canvas 绘图 + 特征提取（界面直接调用）
  web/app.js              Vue 3 单页界面
  web/style.css           取景器 / AR 叠加 / 热力图样式
  build.ps1               PyInstaller 打包脚本
  README.md / README.zh-CN.md
```

## 7. HTTP 接口

| 方法与路径                                                            | 作用                                                                |
|------------------------------------------------------------------|-------------------------------------------------------------------|
| `POST /api/auth/login`                                           | `{username,password}` → `{token,user}`                            |
| `GET /api/engine/landmarks`                                      | 五个景点 + 调色板/纹理（前端据此画示例图）                                           |
| `GET /api/engine/landmarks/<id>`                                 | 故事、诗词、典故、讲解词                                                      |
| `POST /api/engine/recognize`                                     | `{histogram,brightness,edge_density,dominant,thumb}` → 前三名、卷积图、解释 |
| `GET /api/engine/history`                                        | 当前用户的识别记录                                                         |
| `GET /api/engine/summary`                                        | 顶部 KPI 卡数据                                                        |
| `GET/POST/PATCH/DELETE /api/admin/users...`                      | 管理员用户管理                                                           |
| `GET /api/admin/audit`、`/api/admin/audit.csv`、`/api/admin/stats` | 审计与统计                                                             |
| `GET /api/health`                                                | 单实例启动器的存活探测                                                       |

## 8. 常见问题

- **真实照片显示“未能识别”**：分类器基于颜色签名，天空/灰墙占比过高的照片与所有调色板距离都远，
  会按设计被拒绝。想看成功路径请用内置示例，或选主体占满画面的照片。
- **没有声音**：`speechSynthesis` 需要系统安装 `en-US`/`zh-CN` 语音；文字内容始终可用。
- **端口被占用**：若占用者是本应用则复用（单实例），否则向后扫描 29 个端口并写日志。
- **没有弹窗**：缺少 Edge/Chrome 时回退默认浏览器，服务仍在 17845 端口运行。
- **杀毒软件报警**：EXE 未签名，但只打包了 Python、Flask 与本项目，加入白名单即可。

## 9. 设计说明

- 模板库由每个景点的调色板在**六档光照**下确定性生成（固定种子），因此同一建筑拍得偏亮或偏暗
  仍能被正确识别。已用真实 canvas 截图做端到端验证：5 个自绘示例全部识别正确，置信度 78%~98%。
- 特征按**块**归一化后加权（直方图 1.0、主色 1.0、亮度/边缘/卷积 0.2）。若把 35 个数字直接整体
  归一化，卷积块的量纲会压过颜色证据，预测会整体漂移到“最平”的那一类——这个 bug 与修复都写在
  `_build_vector()` 的注释里。
