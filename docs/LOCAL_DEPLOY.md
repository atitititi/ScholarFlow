# ScholarFlow 单机部署手册

适用于个人 Windows 电脑、WSL2 Ubuntu、NVIDIA GPU。应用和私有 PDF 留在 Windows，PostgreSQL、PaddleOCR 和 BGE 在 WSL。浏览器只打开 [本机文库](http://127.0.0.1:8093/)。本机工作区由这台电脑上的本地进程和用户共享，勿用于多人机器、局域网、反向代理或公网。登录注册接口在本机版关闭，旧用户资料没有迁入。

## A. 当前电脑日常使用

在 PowerShell 或 Anaconda Prompt 进入仓库根目录。以下命令按 PowerShell 写法给出。

```powershell
Set-Location "$HOME\Desktop\work\ScholarFlow"
conda activate scholarflow
python -m backend.desktop
```

看到 Open 后访问 http://127.0.0.1:8093/ 。无需另开 npm、登录或手填密码。保持启动终端运行。启动器使用独立数据库 scholarflow_local，按顺序检查并复用 BGE、OCR、网页和 worker。所有服务已经运行时启动器直接返回。首次模型下载可能超过 15 分钟，超时后检查下载日志再重试。

另开终端，在相同环境和目录检查状态。检查不发送模型请求。

```powershell
python -m backend.desktop --check
```

等上传、OCR 和翻译结束再按 Ctrl+C 停止本次启动的进程。复用的服务保留，数据库继续运行。若 WSL 模型仍占用显存，在对应 WSL 服务终端停止它。不要直接关闭运行其他任务的 WSL 实例。

### 数据流和端口

| 服务 | 地址 | 用途 |
|---|---|---|
| Vue 构建产物 + FastAPI | 127.0.0.1:8093 | 页面、三栏阅读器、单机 API，健康检查 /health |
| PostgreSQL 18 + pgvector | 127.0.0.1:5432 | 论文版本、页段、翻译、进度、任务和向量 |
| vLLM + BAAI/bge-m3 | 127.0.0.1:8001 | 1024 维向量，/v1/models |
| PP-StructureV3 | 127.0.0.1:8081 | 本机版面、公式、表格识别，/health |
| backend.worker --index | 无端口 | 从数据库领取任务、逐页解析、发布索引 |
| BudgetAI | https://budgetai.cc/v1 | 当前使用 gpt-6.2-sol，翻译和 AI 研究需联网，可能计费 |

登录功能仍在多用户版本中。本机后端使用单独的无密码所有者，固定查询该所有者的数据。前端只在内存中持有进程级会话。服务重启后刷新页面。不要将会话密钥、数据库密码或 API Key 写入前端环境变量、截图或 Git。

## B. 新机器首次安装

以下是当前机器的环境布局。需先安装 WSL2 Ubuntu、Windows NVIDIA 驱动、Conda、Node.js 22 和 Git。确认 WSL 中 nvidia-smi 可用，项目目录可以从 WSL 访问。命令按 Windows 和 WSL 区分。所有安装和运行均使用同一 Windows 用户。

### 1. Windows 环境

在仓库根目录运行。已有环境可跳过创建。

```powershell
conda create -n scholarflow python=3.11 -y
conda activate scholarflow
python -m pip install -r backend/requirements.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
```

构建生成 frontend/dist，正式使用时无需 Vite。首次安装请确保没有设置 VITE_WORKSPACE=accounts。更新前端后重新构建并刷新页面。

### 2. 在 WSL 准备 PostgreSQL

当前机器为 PostgreSQL 18。使用 Ubuntu 软件源已有的 PostgreSQL 主版本和匹配的 pgvector 包，若系统已安装其他主版本，按 pg_lsclusters 的实际版本替换。检查目标集群端口为 5432。以下命令仅在全新环境运行，不重建已有角色和库。

```bash
sudo apt update
sudo apt install postgresql postgresql-client python3-venv
pg_lsclusters
# 例如当前机器主版本为 18，软件源需要提供对应包
sudo apt install postgresql-18-pgvector
sudo service postgresql start
sudo -u postgres createuser --pwprompt scholarflow
sudo -u postgres createdb -O scholarflow scholarflow_local
sudo -u postgres psql -d scholarflow_local -c 'CREATE EXTENSION IF NOT EXISTS vector;'
```

已有 scholarflow 角色时直接复用并跳过 createuser。Windows PowerShell 从项目根目录保存数据库密码和 API Key，凭据只进入 Windows 凭据管理器。此处 DB 密码为数据库角色的密码。

```powershell
python -m experiments.config --only db
python -m experiments.config --only api
$env:SCHOLARFLOW_DB='scholarflow_local'
python -m alembic upgrade head
python -m alembic current
```

当前版本为 0011，升级时以仓库 head 为准。不要在旧实验库或含有用户数据的库上重新初始化。默认凭据也可通过进程环境 PGPASSWORD 和 BUDGETAI_API_KEY 注入。配置位置见 experiments/config.py。本机模式不需要运行 backend.setup_local。

### 3. 在 WSL 安装两个独立模型环境

在 WSL 进入仓库根目录。假设已安装 python3.11 和兼容 vLLM 的 Python，本机 vLLM 环境为 Python 3.14.4。若 WSL 缺少指定解释器，需要先安装对应版本及 venv 支持。两种模型使用独立环境，目录与启动器一致。

```bash
python3.11 -m venv ~/ppstructure/.venv
~/ppstructure/.venv/bin/python -m pip install paddlepaddle-gpu==3.3.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
~/ppstructure/.venv/bin/python -m pip install -r ocr/requirements.txt
python3.14 -m venv ~/.venv
~/.venv/bin/python -m pip install vllm==0.35.0
```

如果 ~/.venv 已经用于其他项目，请先为 BGE 准备专用路径，同时调整 experiments/retrieval/serve_bge.sh 中的 PATH。启动器先启动 BGE，再加载 OCR。首次需要联网下载模型。BGE 脚本会优先查找 Windows 用户目录下匹配修订号的 Hugging Face 缓存。GPU 与驱动须兼容上述安装包。本方案未验证纯 CPU 的 BGE 部署。

### 4. 启动和验收

回到 Windows，执行 A 节命令。若需要分开排障，在不同终端运行以下命令。不要与已启动的同端口进程重复运行。

```bash
# WSL 终端一，仓库根目录
bash experiments/retrieval/serve_bge.sh
# WSL 终端二，仓库根目录
~/ppstructure/.venv/bin/python -m ocr.main
```

```powershell
# Windows 终端一
$env:SCHOLARFLOW_DB='scholarflow_local'
python -m uvicorn backend.app.main:create_desktop --factory --host 127.0.0.1 --port 8093 --no-proxy-headers --no-access-log
# Windows 终端二
$env:SCHOLARFLOW_DB='scholarflow_local'
python -m backend.worker --index
```

1. 打开首页，确认左下角为本机文库。拖入两份 PDF，或按住 Ctrl 多选。每篇上限 50 MiB、300 页。
2. 开始上传。每篇独立请求，服务端按内容复用。重试只处理未成功的文件。显示已接收表示服务端已登记，进入处理任务检查解析和索引状态。
3. 确认两篇均为已索引，打开任一篇查看段落和页码。已有正文但未索引时，可先阅读。
4. 点击阅读器顶部的双语翻译，按可见段落调用已配置的翻译 API，可能计费。插图直接显示在原文中。

## C. 常见故障

| 现象 | 处理 |
|---|---|
| 8093 不通 | 先看启动器日志和 --check。确认已生成 frontend/dist、WSL 默认发行版正确、数据库完成迁移。仅用 127.0.0.1 或 localhost，不用局域网地址 |
| 显存不足 | 本机 6 GiB 显卡在双模型工作时余量很小。停止现有 OCR 后运行 python -m backend.desktop --cpu-ocr。它仅影响新启动的 OCR，BGE 仍需 GPU。CPU 路径尚未做整套实测 |
| 排队不动 | 检查 8081/health 及 worker。若 worker 被中断，检查任务失败状态，再通过 /api/v1/jobs/{job_id}/retry 按后端约定重试。仅重新上传相同 PDF 可能复用原任务 |
| 待索引不动 | 检查 8001/v1/models，确认 BGE 已加载。在 PowerShell 设置 $env:SCHOLARFLOW_DB='scholarflow_local' 后运行 python -m backend.indexer，补建当前库缺失的索引 |
| API 翻译不可用 | 检查外发许可、余额、网络、模型名和密钥。运行 python -m experiments.config --only api 更新密钥，不把密钥粘到聊天框 |
| 加载到了旧页面 | 使用 8093，重新构建 frontend 并刷新。5173 是可选开发服务，8090/8092 是原账号服务 |

## D. 备份、恢复与升级

停止导入和编辑，先停止 worker、网页。Windows PowerShell 从仓库根目录执行，备份目录须有足够空间且仅本人可访问。自定义过 SCHOLARFLOW_STORAGE 时，使用实际存储目录替换默认路径。

```powershell
$backup=Join-Path $HOME ("ScholarFlowBackup-"+(Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $backup
$linuxDir=wsl.exe -e wslpath -a "$backup"
wsl.exe -u postgres --cd /tmp -e pg_dump -Fc -f "$linuxDir/library.dump" scholarflow_local
if ($LASTEXITCODE -ne 0) { throw "Database backup failed" }
Copy-Item -LiteralPath "$HOME\.scholarflow\private" -Destination "$backup\private" -Recurse
wsl.exe -u postgres --cd /tmp -e pg_restore --list "$linuxDir/library.dump"
```

数据库和原文目录需成对备份。默认 private 目录可能同时含旧账号的文件，请保密。星标、文件夹和列表要点只在浏览器对应站点的 localStorage 中，数据库备份不含这些设置。新机需重新配置 Windows 凭据。

恢复时先在独立空库验证备份，禁止直接覆盖当前库。下面的命令假设目标机器已有 scholarflow 角色，且已设置上一步的 $linuxDir。

```powershell
wsl.exe -u postgres --cd /tmp -e createdb -O scholarflow scholarflow_restore
wsl.exe -u postgres --cd /tmp -e pg_restore --exit-on-error -d scholarflow_restore "$linuxDir/library.dump"
$env:SCHOLARFLOW_DB='scholarflow_restore'
python -m alembic current
```

把备份 private 复制到空的恢复目录，设置 SCHOLARFLOW_STORAGE 指向它。用 B 节手动命令将两个终端的库名都换成 scholarflow_restore，验证论文、PDF 和翻译。一键启动器固定使用 scholarflow_local。在空白新机上正式恢复时改用空的 scholarflow_local 作为恢复目标，不要提前创建表。升级前先备份，再安装依赖、迁移和重新构建。

## E. 保留的账号版本

需要恢复账号功能时，按 backend/README.md 初始化**独立的账号库**、密钥和账号，运行原 backend.app.main:create_app。开发环境前端设置 VITE_WORKSPACE=accounts 与 VITE_BACKEND_PORT=8090，再启动 npm.cmd run dev。注册仍由 SCHOLARFLOW_REGISTRATION 控制。切回本机版时移除这两个覆盖项。本地版和账号版不自动互相授权，也不复制论文。
## API 设置与用量

点击左下角本机文库打开设置，修改模型、HTTPS API 地址和密钥。密钥保存到当前 Windows 用户的凭据管理器，已有环境变量优先。用量根据当前文库保存的结果统计。处理任务页按实际解析页数显示 OCR 进度。
从侧栏打开 AI 研究可查看或新建对话，可以直接聊天，助手会按需查询整个已索引文库。选择论文或文件夹可限定检索范围，支持全选。单轮最多 10 次模型调用，逐篇研究工具每批最多返回 12 篇的相关片段。发送问题会调用已配置的 API。对话历史保存在当前浏览器。
