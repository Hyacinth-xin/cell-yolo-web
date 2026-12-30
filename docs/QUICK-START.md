# 快速开始

研究人员请先看 [Windows 单机试用说明](windows.md)。解压发布 ZIP 后双击 `Install.cmd`，以后从桌面快捷方式或安装目录里的 `Start.cmd` 启动。单机版使用独立 SQLite 数据库，无需手动安装 Python、Node.js 或 MySQL。

已有 MySQL 部署请先停服备份，再按[升级说明](v2/P0数据保护与升级说明.md)迁移。以下手动初始化步骤只用于新建开发环境。

## 手动配置开发环境

### 第〇步：确认软件和项目目录

| 软件 | 用途 | 检查命令 |
|---|---|---|
| [Miniconda](https://docs.conda.io/en/latest/miniconda.html) | 创建 Python 3.8 环境 | `conda --version` |
| [Node.js](https://nodejs.org/) | 前端，需要 ^20.19.0 或 >=22.12.0 | `node --version` |
| MySQL | 开发数据库，见第二步 | `mysql --version` |

在终端中进入源码根目录，路径请替换为本机项目位置。

```bash
cd "/path/to/cell-yolo-web"
```

用 `ls` 或 `dir` 确认能看到 `README.md`、`backend/`、`frontend/`、`libs/`、`scripts/` 和 `docs/`。下列步骤在同一个终端依次执行。

### 第一步：创建并激活 Python 虚拟环境

使用 Conda 创建并激活名为 `cell-yolo` 的虚拟环境。

```bash
# 创建虚拟环境（指定 Python 版本）
conda create -n cell-yolo python=3.8 -y

# 激活虚拟环境
conda activate cell-yolo
```

### 第二步：安装 MySQL 数据库

开发环境需要 MySQL。已有可用服务时，可直接进入第三步。

#### macOS 用户安装步骤

```bash
# 使用 Homebrew 安装 MySQL
brew install mysql

# 启动 MySQL 服务
brew services start mysql

# 设置 root 密码（按提示操作）
mysql_secure_installation
```

#### Windows 用户安装步骤

1. 下载 [MySQL Installer](https://dev.mysql.com/downloads/installer/)。
2. 运行安装程序，选择 "Developer Default"
3. 按提示完成安装，记住设置的 root 密码
4. 启动 MySQL 服务。
   - 打开"服务"（Win + R，输入 `services.msc`）
   - 找到 "MySQLxx" 服务，右键选择"启动"

### 第三步：配置环境变量

从项目根目录进入 `backend/`。新环境可复制 [`.env.example`](../backend/.env.example) 为 `.env`。如果已有配置，请保留原文件。

```bash
cd backend
```

在 macOS/Linux 上执行 `cp -n .env.example .env`。在 Windows PowerShell 中执行 `if (!(Test-Path .env)) { Copy-Item .env.example .env }`。编辑 `.env` 并核对 `DB_HOST`、`DB_PORT`、`DB_USER`、`DB_PASSWORD`、`DB_NAME`。AI 对话密钥可选。请勿将实际配置文件提交到仓库。

如需把 MySQL 版的账号数据放在源码目录以外，可在 `backend/.env` 中设置 `CELLTRACK_USER_STORAGE_ROOT=D:/cell-save/users`，将示例路径换成本机的绝对路径。重启后端后，新账号注册时留空的路径会自动使用 `<根目录>/<用户名>/models` 和 `<根目录>/<用户名>/outputs`。未设置时根目录为 `backend/.user-storage`。Windows 单机版继续使用自己的数据目录。

已有账号沿用数据库中的路径。修改环境变量或在设置里保存新路径都不会搬运文件。迁移前请停止任务并备份数据库和账号目录，核对模型、视频、任务输出以及旧结果中记录的绝对路径。目标目录缺少原本可读的模型、视频或已完成任务的 `result.json` 时，系统会拒绝切换。迁移完成后请重新登录，刷新浏览器缓存的路径。

### 第四步：安装 Python 依赖

保持在 `backend/` 目录，按[依赖清单](../backend/requirements.txt)安装。

```bash
python -m pip install -r requirements.txt
```

仓库内的 [Ultralytics 与 DeepSORT 源码](../libs/ultralytics/) 位于项目根目录的 `libs/ultralytics/`。保留该目录和 `backend/` 的相对位置。

### 第五步：初始化新的 MySQL 数据库

确认 `.env` 指向新库。保持在 `backend/`，依次创建数据库、迁移表结构、创建初始应用账号。每条命令成功后再继续。

```bash
python scripts/init_db.py --create-only
python manage.py migrate
python scripts/init_data.py
```

这里的 `scripts/` 指 `backend/scripts/`。初始账号 `root` 和密码 `password` 仅用于本地开发应用，Django 管理后台另需管理员账号。初始化不会添加模型。遇到连接错误，请检查 MySQL 服务、`backend/.env` 和数据库权限。

### 第六步（可选）：验证依赖

继续在 `backend/` 检查依赖与处理脚本能否加载。以下命令不需要模型权重。

```bash
python -m pip check
python api/services/convert_results.py --help
```

### 第七步：安装前端 npm 包

从 `backend/` 切换到平级的 `frontend/`，安装 [package.json](../frontend/package.json) 中声明的依赖。

```bash
cd ../frontend
npm install
```

## ▶️ 启动前后端服务

在项目根目录新开两个终端。

**终端 1 启动后端**

```bash
cd backend
conda activate cell-yolo
python manage.py runserver
```

**终端 2 启动前端**

```bash
cd frontend
npm run dev
```

## 🌐 访问开发版

- [前端应用](http://localhost:5173/)，实际地址以 Vite 输出为准。
- [后端连通性检查](http://localhost:8000/api/test/)
- [Django 管理后台](http://localhost:8000/admin/)

如页面提示 500，请检查后端终端的报错，核对数据库连接与迁移状态。

## 科研项目与实验室管理

已有 MySQL 实例请先停服，备份数据库和用户目录。核对 `backend/.env` 指向目标库，在对应 Python 环境的 `backend/` 下运行 `python manage.py migrate`，再重启前后端。已有账号、任务和文件沿用原记录，无需重新初始化。

### 个人分析和协作

- 从侧栏「新建任务」进入个人分析。未加入项目时不显示项目选项。登录后看不到旧任务时，请先核对数据库、账号和存储路径。
- 从「科研项目」新建项目，在「成员与分组」添加已有账号和实验分组。项目内「新建分析」自动选中当前项目，样本编号与实验条件可选。也可以关联已完成的个人任务。一条任务同时只能归入一个项目。
- 加入项目不会自动共享结果。任务所有者展开「查看详情」，可分别授予查看、查看与导出，或撤销共享。撤销后服务器拒绝后续请求，已经下载的副本无法收回。
- 指定其他成员复核后，对方在「待我复核」中查看视频和逐帧图像，填写复核意见。退回后可以补充说明再提交。每轮记录同一任务的提交信息和结论，重新运行分析需创建新任务。复核结束后临时查看权失效，单独授予的共享权限仍有效。
- 任务未提交且项目未归档时，可以解除关联。提交后保留记录，无法移除任务或精简中间帧。项目归档会永久锁定任务和成员名单，结果所有者仍可撤销共享。试用归档请使用合成任务副本。

### 可选的实验室管理

默认关闭。实验室开关只控制成员管理、公共模型及其操作记录，个人分析与科研项目独立使用。管理员不会自动获得他人的项目或个人结果访问权。

仅在需要配置管理员的部署中执行以下操作。先在目标实例注册账号，再在对应环境的 `backend/` 目录运行以下命令，将 `research_admin` 换成已有用户名。

```bash
python manage.py set_lab_admin research_admin
```

命令指定一位管理员，再次运行会更换管理员。首次指定时读取 `CELLTRACK_LAB_ENABLED`，默认值为 `false`。此后开关保存在该实例数据库中。管理员登录后从侧栏「设置 → 实验室管理」切换，立即对整个实例生效。关闭时隐藏入口、禁止实验室接口访问并保留成员和已发布的模型。重新开启后可继续使用。

Windows 单机版使用自己安装目录下的 `data/db.sqlite3`，不会继承 MySQL 的管理员。仅对包含新功能的版本，在单机版注册账号并退出服务后，用新的 PowerShell 窗口在安装目录运行以下命令。把示例用户名改成该单机版的已有账号。运行后关闭此窗口，再用 `Start.cmd` 启动。

```powershell
$current = Get-Content -LiteralPath .\current.json -Raw -Encoding UTF8 | ConvertFrom-Json
$env:CELLTRACK_DATA_DIR = (Resolve-Path -LiteralPath .\data).Path
$manage = Join-Path (Get-Location) "releases\$($current.release)\backend\manage.py"
& $current.python -s -B -X utf8 $manage set_lab_admin research_admin
```

请在受信任的本机环境试用。自由绘图支持执行 Python 代码，模型权重也应来自可信来源。不要直接对公网开放开发服务。详细测试步骤见[手工测试清单第 9 组](手工测试清单.html#group09)。

## 📋 API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/test/` | 测试接口 |
| GET | `/api/session/` | 当前登录账号和实验室权限 |
| GET / POST | `/api/projects/` | 项目列表和创建 |
| GET / POST | `/api/projects/:id/` | 项目详情、分组、授权、复核与归档 |
| POST | `/api/lab/switch/` | 管理员切换实验室功能 |
| GET / POST | `/api/lab/` | 实验室成员和公共模型 |
| POST | `/api/upload/` | 上传视频 |
| POST | `/api/process/` | 启动处理任务 |
| GET | `/api/status/:task_id/` | 查询任务状态 |
| GET | `/api/result/:task_id/` | 获取处理结果 |
| GET | `/api/video/:task_id/` | 获取标注视频 |
| GET / POST | `/api/storage/` | 查看存储占用或管理回收站 |

## 🛠️ 工具使用

### 自由绘图功能

系统提供自由绘图功能，允许用户使用 Python 代码自定义分析细胞追踪数据。

**功能特性**：
- 在线 Python 代码编辑器（基于 CodeMirror）
- 内置 10+ 数据分析示例模板
- 支持多种可视化类型（折线图、散点图、热力图、3D 图等）
- 实时代码预览和执行

**可用的数据变量**：
- `task_data`: 包含完整的任务追踪数据，结构如下：
  ```python
  {
    'task_id': str,
    'task_name': str,
    'video_name': str,
    'row_count': int,
    'truncated': bool,
    'rows': [
      {
        'frame': int,
        'track_id': int,
        'area': float,
        'speed': float,
        'bb_left': float,
        'bb_top': float,
        'bb_width': float,
        'bb_height': float,
        'center_x': float,
        'center_y': float,
        'perimeter': float,
        'circularity': float,
        'aspect_ratio': float,
        'distance': float,
        'migration_speed': float,
        'mean_square_displacement': float,
      },
      ...
    ]
  }
  ```

**示例模板**见 [docs/examples](examples/)。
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

将图像序列转换为视频文件，用于测试系统。

从项目根目录执行以下命令，替换输入图像目录和帧率。选项见[工具说明](../libs/tif-mp4/README.md)。

```bash
cd libs/tif-mp4
python convert.py --input "/path/to/images" --fps 10
```

### 预览回收站任务

开发环境下从项目根目录进入 `backend/`，将“用户名”替换为实际应用账号。此命令只列出超过保留期的已删除任务。更多说明见[数据保护与升级说明](v2/P0数据保护与升级说明.md)。

```bash
cd backend
python manage.py purge_soft_deleted --username "用户名" --days 30 --dry-run
```

## 源码安装与打包脚本

以下路径均相对于项目根目录。

### Windows x64

源码安装和构建需要 Node.js 和 npm。双击 [scripts/windows/Install.cmd](../scripts/windows/Install.cmd) 安装单机版，默认位置为 `%LOCALAPPDATA%\CellTrack`。可用 [Start.cmd](../scripts/windows/Start.cmd) 启动默认安装。自定义目录请使用 [setup.ps1](../scripts/windows/setup.ps1) 的 `-InstallDir` 参数，安装后从目标目录启动。

运行[构建脚本](../scripts/windows/build-windows.ps1)后，ZIP 和 SHA256 校验文件位于 `build/`。发布包的安装入口直接放在解压目录，使用方法见 [Windows 单机试用说明](windows.md)。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\windows\build-windows.ps1
```

默认构建会在临时目录运行 `npm ci`，已有与锁文件匹配的 `frontend/node_modules` 时，可以给构建命令追加 `-UseInstalledNodeModules`。不覆盖原来的 `frontend/dist`。

### macOS 和 Linux

以下命令只让[开发环境辅助脚本](../scripts/unix/setup.sh)检查目录，去掉参数才会启动配置流程。

```bash
bash scripts/unix/setup.sh --check-paths
```

## 安装回归检查

从项目根目录用 PowerShell 运行。第一条只核对路径和脚本语法，第二条也核对 ZIP 中的入口、文件清单及校验值。请将文件名替换为本次产物。

```powershell
.\scripts\tests\check-layout.ps1
.\scripts\tests\check-layout.ps1 -Archive ".\build\CellTrack-Windows-x64-日期时间.zip"
python -I -B .\scripts\tests\test_setup.py
```

安装完成后，开发者可以在临时目录启动独立服务，用合成数据验证登录、导入、逐帧查看、精简、恢复和清理。指定实际安装目录，测试不使用已有研究数据。

```powershell
$install = Join-Path $env:LOCALAPPDATA 'CellTrack'
$current = Get-Content -LiteralPath (Join-Path $install 'current.json') -Raw -Encoding UTF8 | ConvertFrom-Json
& $current.python -I -B -X utf8 .\scripts\windows\smoke_test.py $install
```

人工验收请打开[手工测试清单](手工测试清单.html)。可在已装依赖的环境中运行 `python scripts/tests/make_demo.py` 在 `build/test-data/` 生成试用资料包 `CellTrack-QA-60f.zip`。分发时把这份资料包和 Windows 安装包分开发送。资料包解压一次，里面的 `CellTrack-Demo-60f.zip` 留给「导入任务」使用。

## 更多文档

- [自由绘图 MVP 设计说明](v1/自由绘图MVP设计说明.md)
- [API 集成指南](../frontend/docs/API-INTEGRATION.md)
- [前端开发文档](../frontend/docs/DEVELOPMENT.md)
- [软件需求分析文档](v1/软件需求分析文档_v1.md)
- [项目日志](v1/项目日志.md)
- [原型设计文档](v1/原型设计文档.md)
