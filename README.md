# CellTrack Web

细胞分割与追踪系统的 Web 应用，基于 YOLOv8 和 DeepSORT 实现。

## 从这里开始

- **Windows 试用**　完整解压发布 ZIP，双击顶层的 `Install.cmd`。首次安装需联网。以后使用桌面快捷方式或安装目录下的 `Start.cmd`。详见[安装与空间管理](docs/windows.md)。
- **从源码安装**　双击 [scripts/windows/Install.cmd](scripts/windows/Install.cmd)，需要 Node.js 和 npm 编译网页。已有 MySQL 部署请先阅读[升级说明](docs/v2/P0数据保护与升级说明.md)。
- **开发与发布**　[快速开始](docs/QUICK-START.md)包含开发环境配置、构建 ZIP 和路径检查命令。
- **手工验收**　用浏览器打开[手工测试清单](docs/手工测试清单.html)，可按项记录结果、导出问题或打印。生成样例的方法见[快速开始](docs/QUICK-START.md)。

## ✨ 功能特性

- **视频上传**: 支持 MP4、AVI、MOV 等格式的视频上传
- **细胞检测**: 使用 YOLOv8 进行细胞分割检测
- **细胞追踪**: 基于 DeepSORT 算法实现细胞轨迹追踪
- **参数自定义**: 支持调整置信度阈值、图像尺寸、输出帧率等参数
- **任务进度**通过轮询更新
- **存储管理**提供任务回收站、还原、永久删除、可选保留期限和中间帧精简
- **科研项目**支持自选分组、关联历史任务、按结果共享、复核及归档。个人分析无需创建项目。
- **实验室管理**默认关闭，可选用成员管理与公共模型。管理员设置及共享范围见[协作说明](docs/QUICK-START.md#科研项目与实验室管理)。
- **结果展示**: 标注视频播放、细胞统计、轨迹数据查看
- **自由绘图**: 支持自定义 Python 代码分析细胞追踪数据
  - 在线 Python 代码编辑器（基于 CodeMirror）
  - 内置 10+ 数据分析示例模板
  - 支持多种可视化类型（折线图、散点图、热力图、3D 图等）
  - 实时代码预览和执行
- **动态标注工作台**　打开已完成的任务，默认在原始影像上叠加全部可用轨迹。可切换检测框、中心点、编号和轨迹线，点击细胞聚焦，滚轮缩放，拖动平移。通过「双屏对照」可按同一帧号比对原始影像或算法画面。
  - 在「标注图层」中切换全部、纳入分析或排除的短轨迹。右侧统计只计算纳入的轨迹。「数据质量」可核对筛选前后的数量并导出摘要。保留率不表示识别准确率。
  - 有筛选记录的任务沿用保存的分析清单。缺少筛选记录但保留原始轨迹的旧任务，仅在工作台按至少 3 次观测预览，不改写历史报表。只剩已存轨迹时，无法还原被排除的轨迹。
  - 默认以 **0.5×** 逐帧播放。精简任务从视频按需解码，加载较慢时按帧号顺序等待。帧标记只在当前工作台内保留。
- **原视频对比**　保留原来的双视频播放器。动态标注不可用时也可从这个页签查看已有视频。
  - 原视频和标注视频可左右并排或上下分行显示。
  - 可同时播放、暂停或回到开头并暂停。两路进度不会持续自动校准。
  - 默认以 **0.5×** 慢放，方便观察运动轨迹。可切换为 0.25×、0.5×、1× 或 2×，1× 按各自视频的原速播放。
- **逐帧分析**　切换到独立的「逐帧分析」页签，可回到第一帧、前后切换一帧或输入帧号查看图片及对应数据。
- **其他结果页签**　「细胞详情」展示轨迹明细，「图表绘制」用于可视化分析。
- **数据导出**: 支持 CSV 和 JSON 格式数据导出
- **视频下载**　在「导出数据」中选择「下载视频」，取得算法生成的标注视频。工作台的显示设置不会写入视频。

## 项目目录

| 目录 | 用途 |
| --- | --- |
| [backend/](backend/) | Django 后端、任务处理和单机启动器。数据库维护工具在 [backend/scripts/](backend/scripts/) |
| [frontend/](frontend/) | Vue 页面、组件、前端测试和[开发文档](frontend/docs/DEVELOPMENT.md) |
| [libs/](libs/) | 本地依赖和 [TIF 转 MP4 工具](libs/tif-mp4/README.md) |
| [scripts/windows/](scripts/windows/) | Windows 安装、启动、打包入口。辅助脚本在 `lib/` |
| [scripts/unix/](scripts/unix/) | macOS / Linux 开发环境安装脚本 |
| [scripts/tests/](scripts/tests/) | 安装脚本和 ZIP 目录检查 |
| [docs/](docs/) | 使用指南、[绘图示例](docs/examples/)、历史文档和工程评估 |
| `build/` | 本地发布产物，包含带时间戳的 ZIP 和同名 SHA256 校验文件 |

下文的命令以源码根目录为起点。目录名可以更改。已有账号可能使用自选的绝对存储路径，移动源码前请另外核对这些路径。

## 📚 技术栈

### 前端
- Vue 3.5.27 (Composition API)
- TypeScript 5.9.3
- Vite 7.3.1
- TailwindCSS 4.1.18
- Vue Router 5.0.1
- Pinia 3.0.4
- Axios 1.13.5
- VueUse 14.2.1
- Lucide Icons 0.563.0
- ECharts 5.6.0 (数据可视化)
- ECharts GL 2.0.9 (3D 可视化)
- @codemirror/lang-python (代码编辑器)
- highlight.js (代码高亮)
- marked (Markdown 渲染)
- jszip (ZIP 文件处理)
- Node.js 版本要求: ^20.19.0 || >=22.12.0

### 后端
- Django 4.2.28
- Django REST Framework 3.15.2
- Channels 4.2.2 (WebSocket)
- OpenCV 4.13.0.92
- NumPy 1.24.4
- SciPy 1.10.1
- Pandas 2.0.3
- Polars 1.8.2
- django-cors-headers 4.4.0
- python-dotenv 1.0.1
- PyMySQL 1.1.2
- MySQL（开发部署）或 SQLite（Windows 单机试用）

### AI 模型

#### 当前启用（默认追踪引擎）
- **ultralytics 8.4.21** (本地库，位于 `libs/ultralytics`)
  - YOLOv8 (细胞分割/检测)
- **deep-sort-realtime 1.3.2** (目标追踪)
- PyTorch 2.4.1
- torchvision 0.19.1

#### 已实现，待条件成熟后启用
- **HFM-Tracker** (Hybrid Feature Matching Tracker)
  - 专为细胞追踪设计的检测+跟踪一体化算法
  - 核心模块：Contour Attention (CA) 轮廓检测 + Adaptive Confusion Matrix (ACM) 自适应匹配
  - 暂未启用的原因：C 扩展编译复杂、硬件要求较高（推荐 32GB RAM），与项目"科研人员便捷可用"理念暂有冲突
  - 详见：[`docs/v2/HFMTracker技术笔记.md`](./docs/v2/论文及笔记/HFMTracker技术笔记.md)

### 依赖说明

开发环境依赖见 [backend/requirements.txt](backend/requirements.txt) 和 [frontend/package.json](frontend/package.json)。当前 Windows 试用包使用 64 位 Python 3.8.20，前端已编译。Django 的本地库路径由 [backend/backend/settings.py](backend/backend/settings.py) 根据文件位置解析。

## 🔌 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/test/` | 测试接口 |
| POST | `/api/upload/` | 上传视频 |
| POST | `/api/process/` | 启动处理任务 |
| GET | `/api/status/:task_id/` | 查询任务状态 |
| GET | `/api/result/:task_id/` | 获取处理结果 |
| GET | `/api/video/:task_id/` | 获取标注视频 |
| GET / POST | `/api/storage/` | 存储统计和回收站管理 |

## 🛠️ 工具

### 自由绘图功能

位置: `docs/examples/`

提供 10+ 个数据分析示例模板，支持用户使用 Python 代码自定义分析细胞追踪数据。

**可用的数据变量**：
- `task_data`: 包含完整的任务追踪数据，包括 frame、track_id、area、speed、position 等字段

**示例模板**：
- `case01_data_structure_and_basics.py` - 数据结构展示和基础处理
- `case02_histogram_speed_distribution.py` - 速度分布直方图
- `case03_scatter_multiframe_positions.py` - 多帧位置散点图
- `case04_heatmap_density_multiframe.py` - 多帧密度热力图
- `case05_normalized_trajectories.py` - 归一化轨迹分析
- `case06_multi_metric_timeseries.py` - 多指标时间序列
- `case07_distribution_panels.py` - 分布面板图
- `case08_trajectory_3d_lines.py` - 3D 轨迹线
- `case09_histogram_3d_multiframe.py` - 3D 直方图
- `case10_shape_activity_dashboard.py` - 形状与活动仪表板

**使用方法**：
1. 在分析结果页面点击"自由绘图"按钮
2. 从模板列表中选择一个示例或编写自定义代码
3. 点击"运行"按钮执行代码
4. 查看生成的可视化结果

### TIF 转 MP4 工具

位置: `libs/tif-mp4/`

将图像序列（如 tif、png、jpg 等）组合成 MP4 视频文件。

**使用方法:**
```bash
cd libs/tif-mp4
python3 convert.py --input /path/to/images --fps 10
```

详细说明见: [libs/tif-mp4/README.md](./libs/tif-mp4/README.md)

### 回收站与空间清理

在「存储管理与回收站」中恢复任务、精简中间帧或确认永久删除。默认永不自动清理。维护命令 [purge_soft_deleted.py](backend/api/management/commands/purge_soft_deleted.py) 默认只预览，详见[数据保护与升级说明](docs/v2/P0数据保护与升级说明.md)。

## 🤝 贡献

欢迎提交 Issue 和 Pull Request！

## 📄 许可证

MIT License
