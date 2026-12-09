# 农业病虫害识别与防治专家 —— 《人工智能导论》期末实践（项目 18）

一个完全离线的叶片病害诊断专家：浏览器提取 20 维颜色/纹理特征，一对多线性 SVM 与 KNN 投票给出
Top-3 诊断，再输出三段式、生物防治优先的防治方案。图片不离开本机，运行期不调用任何网络接口。

- **后端**：Python 3.11+ / Flask，SQLite（标准库），纯 Python 实现 SVM / KNN / PCA。
- **前端**：Vue 3（本地 `vue.global.prod.js`），Canvas 2D 特征提取，手写 SVG 图表。
- **桌面版 + 网页版共用一个 EXE**：监听 `0.0.0.0:17848`，同时打开无地址栏的 Edge 应用窗口。

## 1. 演示账号

| 角色   | 用户名       | 密码             |
|------|-----------|----------------|
| 管理员  | `admin`   | `Admin@2026`   |
| 普通用户 | `student` | `Student@2026` |

## 2. 源码运行

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # 桌面窗口 + 网页服务
.\.venv\Scripts\python app.py --web    # 只启动网页服务
```

浏览器打开 <http://127.0.0.1:17848/>。

## 3. 构建单文件 EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

产物为 `dist\CropDoctor.exe`，运行期数据写在 EXE 旁的 `data/`（只读目录时改用 `%LOCALAPPDATA%`）。

## 4. 功能

### 诊断

- 上传 JPG/PNG，或直接选择 5 个内置叶片样本。
- Canvas 流水线把图片缩放到 256×256，提取 20 维特征：RGB 均值/标准差、HSV 均值、
  绿/黄/褐像素比例、超绿指数、边缘密度、边缘强度、拉普拉斯能量、灰度熵、对比度、均匀度、病斑比例。
- 一对多线性 SVM（5 个二分类器）与距离加权 KNN（k=7）按 6:4 融合成最终概率。
- 给出 Top-3 置信条、严重程度与逐特征 z 分数（解释模型看到了什么）。
- PCA 散点展示 200 个训练样本与当前叶片在前两个主成分上的位置。
- 防治方案分为 **立即处理 / 7 天计划 / 预防**，优先生物防治，化学杀菌剂仅作最后手段。

### 知识库

- 5 类：健康、稻瘟病、白粉病、叶斑病、锈病。
- 每类含病原、症状、成因、预计损失与三段式方案。
- 管理员可在“知识库维护”页编辑三段式方案（中英双语），修改写入 SQLite 并立即生效。

### 账号功能

- 诊断历史，可“查看”（用保存的特征重新诊断）与删除。
- 修改密码、深浅色主题、中英文切换、体验反馈。
- 管理端：用户增删改查、停用、重置密码、审计日志（CSV 导出）、数据统计。

## 5. AI 方法映射（课程要求）

| 方法              | 代码位置                                                      | 输入 → 输出                   |
|-----------------|-----------------------------------------------------------|---------------------------|
| 20 维颜色 + 纹理特征提取 | `web/app.js` → `extractFeatures()`                        | canvas 像素 → 20 个 [0,1] 数值 |
| 一对多线性 SVM       | `domain/engine.py` → `SVM_MODELS`、`svm_fit`、`svm_predict` | 标准化特征 → 5 个决策值            |
| KNN 投票          | `_knn_distribution()`                                     | 标准化特征 → 类别概率 + 7 个最近邻     |
| 概率融合            | `diagnose()`                                              | SVM 概率、KNN 概率 → Top-3 置信度 |
| PCA             | `pca_fit` + `PCA_POINTS`                                  | 200×20 矩阵 → 二维投影与解释方差     |
| 专家知识库           | `KNOWLEDGE`、`knowledge_list()`                            | 类别 id → 三段式双语防治方案         |

训练数据在启动时由 5 个原型加固定种子（±0.035 高斯抖动，每类 40 个）生成，结果可复现，无需下载数据集。

## 6. 目录结构

```
18_crop_doctor/
  app.py                  入口 + 元信息 + 演示账号
  core/                   公共基础设施
  domain/engine.py        特征、SVM/KNN/PCA、知识库与路由
  web/                    index.html、app.js、style.css、base.css、ui.js、vue.global.prod.js
  build.ps1 / App.ico     打包
  README.md / README.zh-CN.md
```

## 7. HTTP 接口（节选）

| 方法与路径                                       | 作用                                          |
|---------------------------------------------|---------------------------------------------|
| `GET /api/engine/features`                  | 20 维特征定义、5 类原型、200 个 PCA 点                  |
| `GET /api/engine/diseases`                  | 病害知识库                                       |
| `PATCH /api/engine/diseases/<id>`           | 管理员修改三段式方案                                  |
| `POST /api/engine/diagnose`                 | `{features:[20]}` → Top-3、SVM/KNN 细节、PCA、方案 |
| `GET /api/engine/history`                   | 当前账号的诊断历史                                   |
| `GET /api/engine/history/<id>`              | 用保存的特征重新诊断                                  |
| `GET/POST/PATCH/DELETE /api/admin/users...` | 管理员用户管理                                     |
| `GET /api/admin/audit`、`/api/admin/stats`   | 审计与统计                                       |
| `GET /api/health`                           | 存活探测                                        |

## 8. 排错

- **没有弹窗**：缺少 Edge/Chrome 时退回默认浏览器，手动打开地址即可。
- **端口被占用**：启动器先判断占用者是否本应用，不是则顺延最多 29 个端口。
- **上传被拒绝**：只接受 image 类型；超大照片会在 canvas 中先缩放。
- **真实照片诊断不准**：模型由 5 个教学用原型训练，背景杂物会改变颜色统计；上传前尽量只保留叶片。
- **杀毒软件误报 EXE**：PyInstaller 产物通常未签名，添加信任即可。
- **忘记管理员密码**：停止程序，删除 `data/app.db` 后重启（会丢数据）。
