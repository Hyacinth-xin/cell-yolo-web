# 慧眼识胞工程评估与 Windows 试用版交付方案

评估日期为 2026 年 12 月 14 日，代码基线为 `main` 分支的 `ef150a7`。以下以研究人员在自己的 Windows x64 电脑上独立试用、数据保存在本机为目标。工期和交付路线均为建议。

## 一、交付判断

**现阶段适合开发者陪同、用副本演示。暂缓让研究人员在唯一一份研究数据上独立试用。** 从资源管理、任务提交、进度、结果展示、对比到导入导出，主要功能都有实现。阻碍试用的首要问题是文件保护和结果一致性，其次才是安装。

| 维度 | 已具备的基础 | 当前缺口 |
|---|---|---|
| 功能和界面 | Vue、TypeScript、Pinia、按功能划分的界面、图表和绘图示例 | 新建任务后的定位、失败反馈、首次模型准备还需要人工协助 |
| 后端与数据 | Django 模型、8 个应用迁移、按领域拆分的视图、独立处理进程 | 直接 SQL 与 ORM 并存，数据库状态、文件和界面可能不一致 |
| 科研结果 | 能保存逐帧明细、CSV、JSON 和可分享的任务包 | 部分指标定义与过滤范围不同，导入不保留全部原参数，缺少版本和来源记录 |
| 可靠性 | 有任务状态表、进度回调、软删除字段和清理命令 | 异常时可能误报成功、误清理已有文件，任务中断后缺少恢复机制 |
| 构建与维护 | 有依赖清单、前端锁文件、安装指南和双平台脚本 | 默认安装路径有误，开发环境尚未转化为可重复构建的发行环境，应用回归测试不足 |

**建议保留 Vue 和 Django。** 先做 Windows 单机 CPU 版，交付一个安装向导、一个桌面快捷方式、一个本地网页。研究人员不用安装 Python、Conda、Node.js、MySQL 或手动开启终端。联网对话和 GPU 加速可以独立于基础版提供。

## 二、验证记录

验证使用已安装的本机依赖、临时目录、内存数据库和合成数据。未连接实际 MySQL，未加载个人配置中的密钥，未运行安装脚本、导入真实数据包或加载权重做推理。示例目录 `cell-save` 仅核对了模型文件名和大小。下列临时改动没有写入项目源码。

| 验证 | 结果 | 结论边界 |
|---|---|---|
| Windows 脚本路径 | PowerShell 7 语法解析通过，但实际推导的 `E:\web\QUICK-START.md` 不存在。Shell 脚本按当前布局推导的同级 `web` 也不存在 | 在执行安装前就会退出 |
| 前端构建 | Node 22.15.0 下 `npm run build-only` 成功，`npm run type-check` 报 3 个错误。仅在临时副本去掉 [aiRoles.ts 第 37 行](../../frontend/src/utils/aiRoles.ts#L37) 中包围 `<<` 的反引号后，完整 `npm run build` 通过 | 已定位当前构建阻断点。使用现有依赖，未做全新安装 |
| 同地址访问 | 原有 Django 路由下根页面和进度深链接返回 404。在进程内临时挂载构建产物并增加前端路由回退后，首页、登录、进度、对比、入口 JS/CSS 与 `/api/test/` 均返回 200，未定义的 API 保持 404 | Django 测试客户端验证了路由可行性，尚未验证浏览器交互和正式服务器 |
| 后端基线 | 本机 `cell-yolo` 为 Python 3.8.20、Django 4.2.28、PyTorch 2.4.1+cpu。`pip check` 通过。隔离环境下 Django 系统检查通过，迁移差异检查未发现待生成项，`test api` 发现 0 个测试 | 依赖元数据一致不代表从零可安装，测试数为零也不能证明业务正确 |
| SQLite 可行性 | 覆盖进程内数据库配置并禁止 PyMySQL 连接。8 个应用迁移全部通过，6 张业务表创建成功，用户、视频、模型、任务、进度和合成明细的 ORM 读写通过 | 可以复用模型和迁移。直接连接 MySQL 的业务接口还没有移植 |
| 模拟保存失败 | 替换视频处理、模型子进程和数据库连接，让 `process_and_save` 抛出写入异常。记录到更新任务为完成、进度为 100% 的两条 SQL | 已复现错误分支，未对用户数据库执行 SQL |
| 合成数据一致性 | 固定大小的方框在第 1、3、4 帧的横坐标为 0、10、15。第 3 帧 JSON 速度为 5，CSV 和 SQLite 均为 10。另一条仅出现一次的轨迹在 JSON 中保留，在 CSV 和库中被过滤 | 复现了输出口径差异。没有评估模型准确率或实际研究样本 |

## 三、试用前优先修复

### 1. 保护原始文件和既有任务

- **导入失败可能误删已有视频。** [导入逻辑](../../backend/api/views/data.py#L545)按用户名下的文件名复用视频 ID，[异常回滚](../../backend/api/views/data.py#L681)随后按该 ID 删目录、软删记录。[上传接口](../../backend/api/views/video.py#L86)也按文件名复用。同名的两份拍摄记录可能被当作同一份。建议用内容摘要核对，冲突时另存，先在临时目录校验，记录本次新建的文件和记录，只对它们做失败清理。
- **自选目录必须与软件管理的文件区分开。** [删除用户接口](../../backend/api/views/auth.py#L473)会递归清理配置的模型及输出目录。未确认当前界面提供直接入口。[删除任务](../../backend/api/views/task.py#L704)虽然软删记录，却立即移除任务目录。建议默认保留用户文件，为软件管理的内容设置专属子目录和清单，提供回收与显式清理。修复前用副本测试，暂不开放相关删除操作。

验收时用两个同名、内容不同的测试文件，模拟导入中断、重复导入和账号清理。逐一比较旧文件摘要、原任务引用和同目录无关文件，均须保持不变。

### 2. 保证“已完成”代表结果真的可用

[处理器](../../backend/api/services/video_processor.py#L231)捕获保存异常后正常返回，[调用方](../../backend/api/views/task.py#L245)便写入成功状态。前端[加载历史](../../frontend/src/stores/analysisStore.ts#L210)还会把所有非处理中状态都转为完成，包括等待和失败。两处都要修。

- 把必要产物写入临时区，检查可读性、记录数和文件清单后发布。区分没有检出结果、输入无效和写入失败，保留阶段、错误和重试入口。重试不能重复写入明细。
- 为等待、运行、失败、中断和完成定义一致的状态。单机先限制为一个后台处理任务，其余排队。[现有守护线程](../../backend/api/views/task.py#L166)随进程退出而中止。重启时识别未结束任务，允许重新运行，首版无需实现逐帧续算。
- [新建任务](../../frontend/src/views/analysis/UploadView.vue#L213)在跳转前清空了待选任务 ID。保留局部 ID，提交失败后允许修改选择并重试。

### 3. 统一结果定义并保留来源

- [JSON 计算](../../backend/api/services/video_processor.py#L314)对位移除以帧差，[CSV 和数据库计算](../../backend/api/services/preprocess_data.py#L64)把位移直接写作速度。建议共用一次计算，标明单位、缺帧处理和首帧是否计入平均值。将原始轨迹数、[过滤后轨迹数](../../backend/api/services/preprocess_data.py#L171)分开标注。
- [输出中的置信度](../../backend/api/services/convert_results.py#L350)固定写为 1.0，界面又显示平均置信度。[面积、周长与圆度](../../backend/api/services/preprocess_data.py#L45)来自矩形框。发布前把占位值标为不可用或隐藏，界面和导出明确标注“外接框面积”等定义，避免被理解为轮廓实测值。
- [任务包导入](../../backend/api/views/data.py#L508)改写创建时间，[推算帧率](../../backend/api/views/data.py#L604)并[填入固定参数](../../backend/api/views/data.py#L649)，随后重算明细。建议增加版本化清单，保存原始时间、导入时间、输入和权重文件摘要、软件版本、计算规则、实际参数及单位。旧包缺失项显示未知。原结果与重新计算的结果分开保存。

## 四、现有安装为什么依赖开发机

| 环节 | 证据与建议 |
|---|---|
| 目录和执行结果 | 评估时的脚本依赖名为 `web` 的目录。后续已整理为 [Windows 单机版安装](../../scripts/windows/setup.ps1) 和 [Unix 开发环境安装](../../scripts/unix/setup.sh)。源码脚本按自身位置定位项目，分发 ZIP 的入口保持在解压目录顶层。参阅[当前安装说明](../windows.md)。 |
| 初始化 | [init_db.py](../../backend/scripts/init_db.py#L81)在建库后、迁移前就查表和写用户。[init_data.py](../../backend/scripts/init_data.py#L75)又尝试补回 [0007 已删除的字段](../../backend/api/migrations/0007_remove_task_total_frames.py#L13)，[账号存在时返回失败](../../backend/scripts/init_data.py#L169)。建议只由迁移管理表结构，统一为创建空库、迁移、可重复执行的首次配置。已有安装再次运行时保留配置和数据 |
| 依赖 | [requirements.txt](../../backend/requirements.txt#L18)固定 OpenCV 4.13.0.92 和 NumPy 1.24.4。本机 OpenCV 包元数据对 Python 3.9 及以上要求 NumPy 2 或更高，直接套用 README 的新版 Python 建议会冲突。现有 3.8 环境可留作行为对照。[Python 3.8](https://devguide.python.org/versions/) 和 [Django 4.2](https://www.djangoproject.com/download/) 均已结束官方支持。建议在独立构建环境验证受支持的 Python 与 Django 5.2 LTS 组合，重解依赖，分开锁定运行、开发及可选 GPU 依赖 |
| 推理库 | [Django](../../backend/backend/settings.py#L28)把 `libs` 放到路径首位，[子脚本](../../backend/api/services/convert_results.py#L34)插入的是 `libs/ultralytics`。在本机按两种顺序探测，分别解析到仓库 8.0.3 与环境 8.4.21。实际跟踪类来自本地 `deep_sort_pytorch`。先记录并验证真实运行的模块位置与版本，再固定打包清单。不要直接删除任何一份库 |
| 模型与示例 | 仓库未跟踪权重，另一个工作目录有 `best_origin.pt` 与 `best_split.pt`，合计约 45.6 MiB。[助手文案](../../backend/api/ai.py#L56)称已预置，但[初始化](../../backend/scripts/init_data.py#L221)跳过默认模型，[创建任务](../../backend/api/views/task.py#L115)需要模型记录和实际文件。发布时校验来源与摘要、注册可用模型，并带上 [docs/examples](../../backend/api/views/free_plot.py#L178) |
| 程序与数据 | [默认路径](../../backend/api/views/auth.py#L114)跟随程序目录，[更新设置](../../backend/api/views/auth.py#L295)引用的 `backend/api/scripts` 与实际 `backend/scripts` 不符。建议独立设置用户数据目录，把路径配置从工作目录中移出。升级前备份，卸载默认保留 |

## 五、三种交付范围

以下按一位熟悉项目的全栈开发者、一个 Windows x64 CPU 目标、已有可供测试的权重和测试机估算，均为从当前版本出发的粗略人日，**各行不相加**。不含跨平台适配、签名采购、许可确认、旧库全量迁移和模型准确率验证。

| 目标 | 研究人员实际要做什么 | 主要工作 | 预估投入 |
|---|---|---|---|
| A. 辅助安装脚本 | 预先具备 Conda、MySQL，首次联网，双击安装和启动入口 | 修路径、前端构建、建库顺序、错误处理、日志与重复安装。预构建前端可免装 Node | 2–4 人日，只改善部署，仍需陪同测试 |
| B. 单机离线试用版 | 解压至本地，双击启动，选择数据位置，浏览器自动打开 | 修复第三节关键问题，迁移核心业务至 SQLite，带齐私有运行环境、模型和静态资源，提供诊断和干净机器回归 | 15–25 人日，优先覆盖主流程，未验收的功能暂不开放 |
| C. Windows 安装包 | 双击 `Setup.exe`，按提示安装，以后点桌面图标 | 在 B 基础上补齐所有拟开放功能的回归、升级备份、异常恢复、卸载保留数据与多机验证 | 20–35 人日，约 4–7 个工作周 |

**推荐直接按 B 的目录结构开发，再用 C 的安装向导分发。** 如果近期只有一次演示，可以先做 A。若研究人员已经有统一管理的实验室工作站，可把 A 集中装在那台机器上供现场试用。多人联网共享涉及单独的账号、数据权限和部署设计，不能直接沿用单机设置。

### 单机版如何落地

1. **前端在发布机编译。** 构建时用 `npm ci` 和 `npm run build`。发布包带静态文件，由同一个本地服务处理网页、静态资源和 `/api/`。为 [Vue 历史路由](../../frontend/src/router/index.ts#L16)配置回退，避免刷新白屏。保留现用的[状态轮询](../../frontend/src/stores/analysisStore.ts#L357)。启动器只监听回环地址，处理端口占用、重复启动、就绪检测和退出。按 [Django 部署建议](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)使用正式 WSGI 或 ASGI 服务，关闭开发调试。
2. **单机默认 SQLite。** 五个视图模块内共 24 处直接调用 `pymysql.connect`，另有 [MySQL 专用更新语句](../../backend/api/views/task.py#L218)、[清理命令](../../backend/api/management/commands/purge_soft_deleted.py#L72)和脚本依赖。优先迁移账号与路径、模型及视频、任务和导入导出到 Django ORM 与事务，保留原 MySQL 配置供现有部署使用。采用短事务、批量写入和单任务队列，验证 [SQLite 并发写入限制](https://docs.djangoproject.com/en/5.2/ref/databases/#database-is-locked-errors)。新装创建本地库，老库迁入另做可核对、可回退的转换。
3. **随包交付独立的 Python 运行目录。** 包含实际解释器、依赖、FFmpeg、后端脚本、模型与示例。[视频处理](../../backend/api/services/video_processor.py#L154)用 `sys.executable` 调子脚本，[绘图](../../backend/api/services/free_plot_executor.py#L299)另启进程。[PyInstaller 冻结程序中的 sys.executable](https://pyinstaller.org/en/stable/runtime-information.html#using-sys-executable-and-sys-argv-0)指向程序自身，直接冻结会改变上述调用语义。优先验证[应用私有 Python](https://docs.python.org/3/using/windows.html#the-embeddable-package)，构建时配齐依赖。一个安装文件可以安装出多个程序文件。本机现有 CPU 环境文件合计约 1.95 GiB，含开发依赖，不等于最终压缩包大小。
4. **首次启动自动准备工作区。** 在用户可写位置创建数据库、配置、日志、缓存及专用数据目录。允许更换大文件存储盘。初始化要可重跑，检查数据库、磁盘、模型与编码组件后再打开页面。离线时基础功能独立可用。[AI 对话](../../backend/api/ai.py#L163)会把对话内容发送给配置的服务，建议默认关闭并说明数据去向。发行包排除开发机 `.env`、用户数据和密钥。
5. **最后封装和分发。** 可用 [Inno Setup](https://jrsoftware.org/inno-setup) 生成当前用户可安装的向导、快捷方式和卸载入口。发布清单单列主项目、第三方库、权重及编码器来源和许可。README 写 MIT，本地 [Ultralytics 源码](../../libs/ultralytics/__init__.py#L1)标 GPL-3.0，已安装包元数据标 AGPL-3.0。正式分发前按实际交付内容核对授权和随附材料。

## 六、性能、维护与验收

- [视频编码](../../backend/api/services/convert_results.py#L250)先把所有图像保留在内存。以 1,000 帧 1920×1080、三通道、每通道一字节估算，单是像素约 5.8 GiB。建议逐帧写入编码器，按需保留中间帧，提前估计磁盘占用。[ZIP 导出](../../backend/api/views/data.py#L324)也宜改为临时文件或流式下载。
- [侧栏](../../frontend/src/components/common/layout/Sidebar.vue#L36)每 10 秒请求任务列表判断服务是否在线，[列表接口](../../backend/api/views/task.py#L495)会逐项查库、读取完整结果。用轻量接口检查服务，列表分页仅取摘要，点开任务再取明细。[保存明细](../../backend/api/services/preprocess_data.py#L327)可将每条记录查询一次任务改成每个任务查询一次、分批写入。
- 将以上合成数据和异常分支固化为自动回归测试。每次改动至少运行前端类型检查、完整构建、后端检查、迁移和业务测试。按功能拆分较大的对比页及侧栏，把状态转换和指标定义从界面抽离。仓库当前未见应用级持续集成配置。

**交付试用的验收清单**

- [ ] 在没有开发工具、MySQL 或独立显卡的干净 Windows 机器上，用普通用户断网安装。中文和空格路径可用，重复启动不会开启第二套服务。
- [ ] 预置模型可选。用授权的短样例完成创建、进度、结果、播放、导出、重新导入和重启后查看。断网时没有隐式下载等待。另用代表性长视频记录峰值内存、磁盘和耗时。
- [ ] 对照合成数据核验页面、数据库、CSV 和 JSON 的单位、跨帧速度、过滤数量及置信度。导出再导入保留原参数和来源。
- [ ] 模拟文件写入失败、磁盘不足、中途退出、同名导入失败、模型缺失和端口占用。给出可操作的提示，失败任务不显示成功，重试不重复入库。
- [ ] 验证升级前备份、失败恢复、重复安装、卸载再安装。原视频、历史任务、自选目录下其他文件和旧数据库均得到保留。

## 2026-12-15 复核 · 视频播放和逐帧分析

上次评估将播放列入验收清单，漏查了中文 README 与页面的差异。[早期记录](赛前准备.md#L7)已经指出浏览器差异，后来移除了视频上的单帧按钮，文档仍沿用了旧描述。本次已更新 [README](../../README.md#L26)、安装说明和助手提示。以下行号对应本次复核时的源码。

| 旧说明 | 本次核对结果 | 实现位置 |
| --- | --- | --- |
| 双视频与两种布局 | 原片和标注片可以左右并排、上下分行 | [视频元素 190–245](../../frontend/src/components/analysis/video-comparison/VideoComparison.vue#L190)、[布局 486–493](../../frontend/src/components/analysis/video-comparison/VideoComparison.vue#L486) |
| 六档速度 | 应用菜单有 0.25×、0.5×、1×、2× 四档。先前初次打开为原速，手动选 1× 才变为半速。现已将两路默认值定为 0.5×，方便观察轨迹，1× 恢复原速 | [倍率与切换任务 26–59](../../frontend/src/components/analysis/video-comparison/VideoComparison.vue#L26)、[菜单 362–381](../../frontend/src/components/analysis/video-comparison/VideoComparison.vue#L362) |
| 精确前进、后退一帧 | 独立的「逐帧分析」按帧号请求图片。界面第 1 帧对应接口索引 0 | [帧号与图片 126–185](../../frontend/src/components/analysis/frame-analysis/FrameAnalysis.vue#L126)、[控件 277–326](../../frontend/src/components/analysis/frame-analysis/FrameAnalysis.vue#L277) |
| 同步播放、暂停 | 可一起播放、暂停、归零，播放中没有持续校准两路时间 | [控制函数 62–91](../../frontend/src/components/analysis/video-comparison/VideoComparison.vue#L62) |
| 整体、细化两种视图 | 当前有视频对比、细胞详情、图表绘制、逐帧分析四个页签 | [结果页签 71–77](../../frontend/src/components/analysis/layout/ResultHeader.vue#L71) |

### Edge 排查建议

Edge 无界面测试中，播放器组件用 H.264 样片可同时播放、切换速度、暂停和归零。另用本次 Windows 试用包导入 60 帧样例，向原片和标注片请求 `Range: bytes=0-1023`，均收到 HTTP 200 和整段视频，未收到 206 或 `Content-Range`。这提供了拖动定位的排查线索，仍需用曾出现故障的原片复测。此次未在 Safari 复测。

1. 黑屏或打不开时，分别记录原片、标注片、逐帧图片的表现。在 Edge 打开 `edge://media-internals` 查看解码器与错误，参见[微软的播放排查指南](https://learn.microsoft.com/en-us/troubleshoot/microsoft-edge/development/video-playback-issues)。[原片接口](../../backend/api/views/video.py#L92)对多种容器统一返回 `video/mp4`，建议按实际类型返回。遇到不兼容的编码时保留原片，另生成预览副本，可沿用[标注片的 H.264 设置](../../backend/api/services/convert_results.py#L176)。
2. 能播放但跳转困难时，优先给原片和[标注片接口](../../backend/api/views/data.py#L52)补上[分段请求](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Range_requests)，再比较长视频的首播和拖动表现。
3. 核对轨迹时先用「逐帧分析」。如需左右逐帧对比，建议以同一帧号加载两张图片，预取相邻帧，并丢弃快速跳转后过期的响应。可按[手工测试清单](../手工测试清单.html)记录结果。
