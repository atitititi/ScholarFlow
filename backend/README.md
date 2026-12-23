# ScholarFlow · 本地后端、阅读器与范围检索

从仓库根目录运行，使用 Python 3.11。当前机器已有 DB-01 回放库、迁移 0008 和两个预设账号。8090 为真实 PostgreSQL 服务，8091 仅演示 API 契约。禁止对公网开放本地演示配置。

## 已初始化环境

Git Bash 使用以下命令。PowerShell 中将第一行换成 `$env:SCHOLARFLOW_DB='scholarflow_db01_1222'`。每个新终端需要选库一次。

```bash
export SCHOLARFLOW_DB=scholarflow_db01_1222
python -m backend.login_local demo_a
python -m backend.login_local demo_b
python -m unittest backend.tests.test_auth backend.contracts.test_api -v
```

登录助手只在本机 8090 请求令牌，默认只显示当前账号和书架。加 `--copy-token` 可在 Windows 复制 15 分钟有效的令牌，在 [Swagger](http://127.0.0.1:8090/docs) 的 Authorize 中粘贴。使用后清空剪贴板。不要提交、截图或分享令牌。

服务停止时运行：

```bash
python -m uvicorn backend.app.main:create_app --factory --host 127.0.0.1 --port 8090 --no-access-log
```

## 新环境

1. 安装 `python -m pip install -r backend/requirements.txt`。准备独立的 PostgreSQL 库并启用 vector。数据库连接参数来自 experiments/config.py，配置 Windows 凭据可运行 `python -m experiments.config --only db`，也支持 PGPASSWORD。禁止把源库 scholarflow 当作迁移目标。
2. 设置 SCHOLARFLOW_DB 为独立测试库名，初始化脚本仅允许 scholarflow_db01_ 或 scholarflow_dev_ 前缀。运行 `python -m alembic upgrade head`。
3. 若需复现两份同名论文，先按 [DB-01](../docs/DB-01-review.md) 在空测试库运行 `python -m backend.verify_db`。跳过时书架为空，隔离测试需要另备样本。
4. 运行 `python -m backend.setup_local`。Windows 首次生成独立随机密码和签名密钥，存入当前用户凭据管理器，按库名隔离。其他平台用安全方式注入 SCHOLARFLOW_JWT_SECRET、SCHOLARFLOW_DEMO_A、SCHOLARFLOW_DEMO_B。环境变量优先。重复初始化只核对已有密码，不重置账号。
5. 启动应用，再执行上述登录助手。健康检查为 GET /health。缺数据库或签名配置会拒绝启动。

## 上传与任务复验

Swagger 返回 401 时，在 Git Bash 运行 `SCHOLARFLOW_DB=scholarflow_db01_1222 python -m backend.login_local demo_a --copy-token`。刷新 8090/docs，Authorize 中清除旧令牌再粘贴，省略 Bearer 前缀。助手不会自动授权浏览器。

POST /api/v1/documents 上传 file，填写 Idempotency-Key。返回 202 和 job_id，使用 GET /api/v1/jobs/{job_id} 查看状态。等待中的任务可 POST .../cancel，已取消、失败或租约过期的任务可带新键 POST .../retry。GET /api/v1/documents 只列已登记导入源的记录，/library 还包含旧回放数据。已发布的同文件样本复用 ready；全新 PDF 暂停在 pending，等待 DEV-03 消费。

文件按用户 UUID 和内容摘要存入用户主目录 .scholarflow/private，可用 SCHOLARFLOW_STORAGE 指定私有目录。当前应用层上限 50 MiB、300 页、检查超时 30 秒。无文字层页列入 textless_pages。上传文件在进入处理器前可能已由 multipart 暂存，部署时需额外限制请求体。数据库与文件系统无共享事务，进程崩溃可能遗留 .part 或未登记文件，需要后续清理机制。

执行 `python -m unittest backend.tests.test_auth backend.tests.test_imports backend.contracts.test_api -q`，使用 DB-01 回放库。导入测试使用独立临时账号和目录。0003 回退会删除导入来源与请求键，不应在含真实导入记录的库执行。

## DEV-03 阅读和解析

在仓库根目录启动 8090 API。已有演示样本可直接阅读。在已激活的 scholarflow 环境执行 `python -m backend.login_local demo_a --copy-token`，打开 http://127.0.0.1:8090/reader ，粘贴令牌并点“打开文库”。用完清空剪贴板。令牌只在页面内存中保存，刷新后重新粘贴。选择物理页，点击段落后地址片段保存版本、页码和段号。重新打开该链接并授权可定位同一段。右侧 PDF 依赖浏览器内置查看器支持 #page，定位到页，不提供文字框坐标。左侧按空行分段，表格按单元格文本显示。

新文件先按 [OCR 启动说明](../ocr/README.md) 启动 WSL 服务。在另一个 Windows 终端使用与 API 相同的数据库和私有目录，执行 `python -m backend.worker`。加 `--once` 只检查一次、最多处理一个任务。运行后端测试前停止同库 worker，以免认领临时任务。服务离线时保留 pending。每次把 PDF 发给本机 8081，仅识别指定页，逐页提交。失败后通过原 retry 接口继续。ready 表示可以阅读，不保证已有检索索引。无文本层和 OCR 空白分别提示，空白页仍可查看原文。

## DEV-04 书架与阅读进度

已有开发库先运行 `python -m alembic upgrade head` 到 0004，再启动 API。降级会删除阅读位置和筛选偏好。使用上面的登录方式进入 /reader。书架列出解析完成或已有发布版本的论文。手动切换未读、在读、已读。翻页保存该页首段，点击段落保存精确段号，空页记为 0。单纯滚动和操作 PDF 内置查看器不会写位置。等到“已保存”再关闭页面。重新登录后优先定位当前筛选内的地址锚点，从无锚点入口进入会打开该筛选下最近更新的版本。

GET /api/v1/shelf 按当前用户筛选并分页，selection 可临时指定 all、unread、reading 或 read。PUT /api/v1/shelf/filter?selection=read 保存账号偏好。PATCH /api/v1/documents/{doc_id}/reading?version={version} 接受 {"state":"read"} 或 {"page":6,"paragraph":8}。两种写入只更新各自字段。当前每个私有版本只属于一个用户，进度以版本为键，重新建立索引不改变版本。不同标签页同时操作同一字段时，以数据库最后写入为准。书架筛选尚未接入检索。

## DEV-05 按范围检索

在 WSL 仓库根目录检查 `curl http://127.0.0.1:8001/v1/models`，本机服务未启动时运行 `bash experiments/retrieval/serve_bge.sh`。BGE-M3 生成 1024 维向量。无需调用付费生成模型。后端依赖仓库内 experiments/retrieval 的分块、BM25、向量编码和 RRF 实现。

回放样本已有发布索引。新上传的 PDF 等待 OCR 解析完成后，在与 API 相同的 Windows 环境和数据库运行 `python -m backend.indexer --version 版本UUID`，省略版本参数会批量处理本库所有未发布且解析完成的文档。该命令是本机管理操作。每页独立切分，单个事务发布全部块、页映射和批次。失败可重跑，已发布文档跳过。空白文档或超长表格可能无法建立索引。重新打开书架刷新已索引列表。

在 /reader 选择当前论文、指定论文（从当前书架勾选）、已读且已索引、全部已索引论文。后两项在当前账号的完整文库里取范围，独立于书架筛选。点击结果回到原文。段落无法唯一匹配时仅标页码。若结果不在当前书架，临时显示全部，不修改已保存的筛选。

POST /api/v1/search 沿用 Bearer 认证。默认 top_k 为 5，允许 1 至 20。下面示例中的 ID 从 GET /api/v1/shelf 取得。

```json
{"scope":"current","doc_id":"文档UUID","version":"版本UUID","query":"这篇论文的对比实验都对比了什么？"}
{"scope":"selected","targets":[{"doc_id":"文档UUID","version":"版本UUID"}],"query":"比较实验"}
{"scope":"read","query":"BGE-Reranker-Large 在 Bamboogle 上的 EM 是多少？"}
{"scope":"all","query":"训练数据集"}
```

显式目标越权或缺失返回 404，未发布返回 409，已读范围为空返回空数组。向量服务不可用返回 503。两路均限定已授权的当前发布批次。BM25 使用简单中英词表扩展，向量路使用原问题，分别取前 20 并按 RRF 融合。score 用于排序，不表示证据充分性。当前按请求构建范围内 BM25，pgvector 精确计算距离，适用于小规模本地验证。表格原文可能含 HTML，客户端按不可信内容显示。

## 统一研究助手（默认）

运行 `python -m pip install -r backend/requirements.txt` 和 `python -m alembic upgrade head`。迁移 0008 新增 research_turns。降级会删除该表中的问答记录。登录 /reader 后在上方选择范围，再在“研究助手”提问。原文检索按钮仅查找证据。旧版固定字段比较折叠保留，方便对照。

POST /api/v1/research 使用 Bearer、Idempotency-Key。请求示意如下，替换文档与版本标识，真实调用可能计费。

```json
{
  "scope": "selected",
  "targets": [{"doc_id":"文档一 UUID","version":"版本一 UUID"},{"doc_id":"文档二 UUID","version":"版本二 UUID"}],
  "query": "两篇工作的监督信号有什么区别？",
  "allow_external": true,
  "allow_lookup": true
}
```

current 使用顶层 doc_id 和 version。selected 选择 1 至 5 篇，按提交顺序映射 P1、P2 等，每篇独立检索再轮流取证。read 和 all 不传文档标识，分别在本人已读或全部已发布论文中进行整体 Top-K 检索，可能只有部分论文被引用。页面展示引用篇数，指定范围还会提示未引用论文。仅范围、账号、文档版本与索引批次一致时可携带 previous 追问，最多沿用上一轮问答与两块已核实的历史来源，计入首轮 5 块上限。刷新后不会自动恢复对话。

每轮需要明确授权。默认最多调用模型一次，开启补查后最多两次，第二次最多使用 7 块。模型自行决定分析角度及 Markdown 排版，后端只校验引用是否来自本轮证据，不能证明该证据在语义上支持相应结论。生成内容禁用外链和原始 HTML，前端仅复制白名单元素并生成引用按钮。论文别名只在当前范围有效。补查由模型指定别名、工具和目标，后端重查授权及发布状态。旧版 /chat 的历史不能混入 /research。

## DEV-06 单篇问答（兼容接口）

在配置好数据库的终端运行 `python -m alembic upgrade head`。迁移 0005 增加 chat_turns，降级会删除对话记录。现有模型配置在 experiments/config.py，服务端非交互读取凭据，必要时在终端运行 `python -m experiments.config --only api`。不要把密钥粘到阅读器中。

旧接口 /chat 仍可独立调用，仅支持本篇。一次调用最多传 5 个各 2400 字符的原文块、问题与必要的上一轮问答。LangChain 调用 BudgetAI gpt-6.2-sol，输出上限 900 Token，超时 45 秒，无自动重试。操作可能计费。切换论文或点“新对话”重置界面与上下文。刷新后不会自动恢复历史。问题和已校验结果保存在本地 PostgreSQL，不保存模型原始输出。

POST /api/v1/chat 需要 Bearer 与 Idempotency-Key。请求字段为 doc_id、version、query、allow_external，追问增加 previous（上一轮 turn_id）。服务端按用户、文档、版本和索引批次检查历史。相同键及请求成功后重放已有结果，复用同一键修改请求返回 409。处理中进程崩溃可能遗留 pending，核查后用新键重发可能再次计费。模型超时后允许用户主动重试。

模型从后端分配的短摘编号中选择依据。后端校验编号，直接返回原文短摘、文件名、页段。answered、partial、insufficient、invalid 分别表示有引用的回答、仅部分可用、检索依据不足、输出格式或引用失败。编号存在仅保证来源可定位，仍需人工确认短摘是否支持结论。当前只把上一轮作为直接上下文。离线测试运行 `python -m unittest backend.tests.test_imports.Imports.test_chat -q`。

## DEV-10 前移子项 · 单篇补查

安装 backend/requirements.txt 中的 LangGraph。默认沿用 DEV-06 单次模式。阅读器勾选“允许模型在所选范围内自主补查一次”后需要重新勾选当轮外发许可。API 对应字段为 allow_lookup 和 allow_external。前者允许追加一次本地工具调用和一次外部模型请求，后者是所有生成请求的必要条件。每轮初次最多 5 块，新增最多 2 块，每块最多 2400 字符。模型每次最多输出 900 Token。首次报告用量达到 12000 Token 或超过 90 秒调度期限时停止新增步骤。已在执行的本地推理可能超过期限。没有按人民币自动结算或月度硬限额。

模型可停止，或通过 JSON 请求 neighbors（指定短摘编号的相邻索引块）、section（按标题关键词匹配）、search（新关键词）。后端固定用户、文档版本与发布批次。补查无新增块时直接保留已有回答，不再生成。返回 lookups、stop、model_calls、usage 与 elapsed_ms。界面可查看目标和新增块数。模型只看到短摘与标题，工具不能指定其他论文。编号有效不保证内容充分，请点击引用核对原文。

离线用例运行 `python -m unittest backend.tests.test_imports.Imports.test_agent_lookup -q`。受控对照脚本 backend/compare_lookup.py 在临时账号中将第 6 页 Baselines 原文拆成两块，映射到单页测试夹具，固定首轮只给第一块。脚本的 --live 会外发并可能收费，必须另有当次授权。此次实测固定流程 5/7、误报 0、1 次请求、4879 Token、9875 ms。补查流程自行选择 neighbors，新增 1 块，7/7、误报 0、2 次请求、9997 Token、17515 ms。计时不含准备首轮候选。固定流程有一条引用只指向标题。样本用于开发，不代表未见论文效果。

## DEV-07 英中段落对照

先选库并运行 `python -m alembic upgrade head`。降级 0006 会删除翻译记录和请求键。登录 /reader，点击英文段落，再点“原译对照”。右侧优先读取缓存，点击左侧另一段会同步定位并重置许可。没有缓存时勾选许可后点击“翻译本段”。只发送当前段完整原文、相关术语与翻译指令。不会自动发送相邻段、整篇论文或聊天记录。BudgetAI 每次最多输出 900 Token，超时参数 45 秒，关闭自动重试。切换页面不会取消已经发送的请求。点击“返回 PDF”恢复原文查看器。

GET /api/v1/translations 使用 doc_id、version、page、paragraph 查询本人的本段缓存。POST /api/v1/translate 使用同样四个 JSON 字段和 Idempotency-Key，新建任务须 allow_external=true。202 返回 job_id。GET /api/v1/jobs/{job_id} 查询状态，ready 后 GET /api/v1/jobs/{job_id}/export 取得原文、译文、译者版本和警告。缓存依据私有版本、位置与正文、服务地址、模型、提示和术语版本隔离。相同请求键重放原任务。失败后用新键和新许可重试，可能再次计费。短任务使用 FastAPI BackgroundTasks，应用中断后超过 120 秒的未完成任务显示为中断，可重试。

仅支持 2400 字符以内的单段，不支持整张 HTML 表格。en-zh-v3 允许模型看到原始数值和上下文，自主选择译法。术语表仅供参考。后端核对可识别的数字、部分单位、公式和数字引用的值与出现次数，变化时拦截。只改顺序则显示警告，需核对方向和对应对象。否定与缩写仅作提示。旧版译文仍在数据库中，新版缓存指纹不同，旧任务不作为新版结果导出。译文不进入原文检索与引用链。当前只接入基础译者，整篇续译与术语编辑见 DEV-13。

离线复验运行 `python -m unittest backend.tests.test_translator backend.tests.test_imports.Imports.test_translation -q`。完整回归运行 `python -m unittest backend.tests.test_auth backend.tests.test_imports backend.tests.test_translator backend.contracts.test_api -q`。

## DEV-08 固定字段比较（旧版实验对照）

运行 `python -m alembic upgrade head`。0007 保存按用户和请求键隔离的比较快照，降级会删除快照。阅读器已移除旧对照面板，常规比较统一使用 /research。下列接口仅供历史实验复现，包含固定数值字段。

POST /api/v1/compare 使用 Bearer 和 Idempotency-Key。请求结构为 `{"query":"两篇的准确率能直接比较吗？","targets":[{"doc_id":"文档一UUID","version":"版本一UUID"},{"doc_id":"文档二UUID","version":"版本二UUID"}],"allow_external":true}`。同键同范围同问题重放，重放前重新验证身份及发布批次。部分抽取失败时保留其余篇的事实。中断请求可能遗留未完成的请求键，重新发起可能计费。

原文事实保留英文。逐项校验值和短摘编号，规则可辅助提取显式指标、切分和百分数。仅在必要条件与单位一致且方法、结果、方向明确时比较报告值。证据不足、条件差异、可能冲突分别呈现。当前按字段文本保守匹配，不能自动判定同义词、实验设计等价性、显著性或因果。仅支持有限数值单位和百分数变化句式。需要人工核实模型提取出的字段与实验是否语义对应。

离线复验运行 `python -m unittest backend.tests.test_compare backend.tests.test_imports.Imports.test_compare -q`。完整回归运行 `python -m unittest backend.tests.test_auth backend.tests.test_imports backend.tests.test_translator backend.tests.test_compare backend.contracts.test_api -q`。S1/S2 用例回放本次授权的两份虚构样本回复，不产生模型费用。

## 边界

POST /api/v1/auth/login 校验 Argon2 密码摘要。GET /api/v1/auth/me 从令牌主体与数据库恢复身份。GET /api/v1/library 及其单项路径只读当前用户未删除的论文元数据。其他用户与不存在的 ID 统一返回 404。当前仅限本机开发，尚无登录限流、刷新令牌或对外 TLS。0002 回退会删除密码摘要和令牌版本，回退前必须备份并安排签名密钥轮换。

## DEV-09 删除与隔离

先在应用使用的数据库执行 `python -m alembic upgrade head`，迁移至 0009。阅读器选择论文后点“删除论文”并确认。API 使用带 Bearer 身份的 `DELETE /api/v1/documents/{doc_id}?version={version}`。

成功返回 204。事务内清除相关派生数据、涉及该论文的整轮问答及比较，保留空文件名的删除标记、失效请求键摘要和必要清理任务。重新导入需新请求键。X-File-Cleanup 为 pending 表示访问已撤回，文件仍待删除。在原存储目录配置下运行常驻 worker 或 `python -m backend.worker --cleanup-only` 重试。无法收回已经下载、已在其他标签页显示或已发往外部模型的数据。

在已初始化双身份的测试库执行以下离线回归。浏览器复验只用可丢弃的测试论文。

```bash
python -m unittest backend.tests.test_auth backend.tests.test_imports backend.tests.test_translator backend.tests.test_compare backend.contracts.test_api -q
python -m alembic check
```

## 阅读器临时上传入口与 QA-01

已启动本地 8090 API、WSL PaddleOCR 8081 和 BGE 8001 时，Git Bash 在项目根目录用同一个应用库启动一个 worker。若已有带 --index 的进程，无须重复启动。

```bash
export SCHOLARFLOW_DB=scholarflow_db01_1222
python -m backend.worker --index
```

在阅读器粘贴令牌，打开文库，点击“＋ 上传论文”。按钮一次选择一份 PDF，最多 50 MiB、300 页。文档状态取自 GET /api/v1/documents/{doc_id}。ready 表示完成 OCR，indexed=true 表示已发布可检索批次。点击“打开并检索”会临时显示全部书架并打开论文，仍需手动提问。当前只追踪最近一次上传，换账号、刷新或新上传会终止旧轮询，后台任务继续。失败任务可重新解析。若先打开阅读，索引完成后再点“打开并检索”更新书架。

--index 只尝试发布本进程新完成的解析任务。BGE 离线或进程中断可留下已解析但未索引的版本。恢复后用前文的 indexer --version 补建。解析失败和索引失败分开处理，避免重复 OCR。

### 本地复验

只在独立开发库运行，使用已配置的数据库凭据和本机依赖。首次准备需启用 vector，初始化两个测试身份。不要在这个库同时运行常驻 worker。以下子 shell 结束后自动恢复原来的应用库选择。

```bash
(
  export SCHOLARFLOW_DB=scholarflow_dev_02check
  bash backend/tests/run_qa.sh
)
```

本地和 CI 共用 run_qa.sh。默认连接 5432，可通过 SCHOLARFLOW_DB_PORT 指定测试实例端口。CI 使用 55432 和空数据库。Windows 连接 WSL PostgreSQL 时，整个回归期间保持 WSL 运行，若出现连接中断先检查 pg_isready。文件清单见 [QA-01-files.txt](../docs/QA-01-files.txt)，只覆盖后端自动回归，未包含 OCR 服务、生产部署工具和论文样本。

演练仅在独立测试进程内合并两个随机账号的候选，三轮依次输出 PASS、DETECTED、PASS。依赖异常或未命中指定断言都会令脚本失败。[CI 工作流](../.github/workflows/qa.yml) 在临时 PostgreSQL + pgvector 上运行，不注入模型密钥。首次安装依赖和下载分词词表可能需要网络。

## DEV-10 跨篇补查与停止

阅读器选中 1 至 5 篇已索引论文，勾选自主补查和本轮外发许可，发送后可点击“停止本轮”。POST /api/v1/research/cancel 使用与原请求相同的 Idempotency-Key 和登录身份。取消只针对当前用户的本轮，已经完成的请求返回 finished。原始请求返回最终状态。请求尚未登记时取消可能返回 404，可重试。关闭页面或新建对话不会自动停止后台执行。

选篇初检的 503 只标记该篇失败。权限、删除与版本变化仍会终止整轮。coverage 逐篇给出 initial 与 references，首次失败仍可通过模型选择的限定补查获得引用。全篇均失败时不调用模型。引用通过编号核对仍需验证语义支持程度。

运行前在数据库占用请求键。模型与工具之间检查取消状态和 90 秒期限，最多一次补查、两次模型请求。首轮报告用量到达 12000 Token 就不再补查。该阈值不能保证整轮总用量不超限。已发出的网络请求可能继续耗时和计费。取消时丢弃检查点之后的迟到回复，保留先前已检查引用的内容。同步请求进程崩溃可能留下未完成记录，目前无自动恢复。

回归入口为 backend.tests.test_imports.Imports.test_research_control，使用临时身份、PostgreSQL、模拟向量与模型响应。

## DEV-11 选篇讨论与证据清单

在阅读器选择「全部」书架，再选「指定论文」，勾选 1 至 5 篇。阅读下拉框仍只显示可读论文。研究助手可保留排队、解析中、解析失败、已取消和未索引的论文。单独的「检索原文」仍要求每篇已索引。「全部已索引论文」使用全库检索，不生成指定论文清单。

GET /api/v1/shelf?selection=all&include_unavailable=true 包含不可用项。POST /api/v1/research 的 selected 模式按 targets 顺序固定论文代号。每篇都计入 paper_count。coverage 中 initial 记录处理状态，finding 区分 cited、insufficient 和 uncited，references 连接实际短摘，roles 表示短摘在本轮论证中的作用。论文代号和引用编号相互独立。引用和清单均取自服务端校验的版本，不以文件名匹配。未授权或删除的论文仍返回 404。

模型可按问题标注支持、反例、限制或背景。不强制任何比较维度。未引用的标签会被过滤，没有提供短摘的论文不能被标成模型判定证据不足。标签仅作核对线索。仅选不可用论文时无模型调用。解析或发布状态改变导致旧范围失效时，刷新书架并开始新对话。

回归入口为 backend.tests.test_imports.Imports.test_five_paper_discussion。五篇夹具用模拟模型验证归属、权限、失败、缺证、追问和重放。点击反例应保留清单并定位原文。

## DEV-12 研究设计

应用库和测试库分别运行 `python -m alembic upgrade head` 至 0011。阅读器在当前论文处填写已核实的发表年，留空保存即恢复未知。PUT /api/v1/documents/{doc_id}/year?version=... 只允许当前用户修改自己的可读版本。修改后应开新对话，避免复用年份不同的结果。历史数据不根据上传时间或引用年份推算。

勾选“研究设计”，在原研究助手中提问并确认本轮外发。对应 POST /api/v1/research 的 design=true。沿用原模型调用预算。本轮引用中的主题由模型归纳，后端对实际引用编号校验后按论文去重，合并大小写不同的同名主题，最多展示六组。分母为当前范围论文总数，指定论文含不可用项。主题可重叠，仅反映本轮引用覆盖，不能代表全文普查或领域趋势。已填写的发表年随对应片段和抽样范围说明传给模型。未知年份传 null。统计量不决定研究结论，时间解释须有原文依据。研究设计只在问题需要时提供方案。

研究建议与正文分开展示。假设、依据、引用、反例或缺口、对照方案、指标和否证条件缺一则不展示该方案。追问只带入标明未验证的方案摘要，引用须从本轮重新取得。校验仅检查字段、引用与归属，不能保证实验科学性、创新性或推理正确。复验入口为 backend.tests.test_imports.Imports.test_study_design。

## DEV-13 术语与整篇续译

运行 `python -m alembic upgrade head` 至 0011。在阅读器打开论文，展开“整篇翻译与续译”。如有需要，每行写一条“原词 = 译法”，保存后看未译清单和当前版本。留空时由模型判断，不内置领域译法。只发送英文词边界匹配的本文术语，支持简单的复数 s。翻译器按上下文处理多义词，不对译文做全局替换。

选择本批次最大请求数（默认 10），确认外发后开始。浏览器按页段顺序串行提交，每段仍使用独立持久化任务。关页、切换论文或暂停会阻止后续发送，当前已发送的请求可能计费。没有独立的常驻整篇队列。重新打开后刷新进度并重新授权即可续译。超时或请求失败时停止本批，已完成段落保留。中断未完成的任务超过 120 秒后可刷新重试。重试可能再次计费。HTML 表格和超过 2400 字符的段落保留在未译清单，空白页另列。请求上限按当前浏览器批次计，不能替代供应商账户费用上限。

GET /api/v1/documents/{doc_id}/translation-plan?version=... 返回进度、术语与各段状态。PUT 同路径下 glossary 接收 revision 和 terms，拒绝过期写入。POST /translate 批量处理时携带 revision，版本冲突需刷新。每段缓存按实际匹配的术语、原文位置、内容和译者配置计算。旧版 v2 译文保留在历史中，不自动当作 v3 成果。历史导出 current=false，界面标注原版本。v3 修改单个术语后，无关段落可以沿用旧版本的有效缓存。

本地回归见 backend.tests.test_imports.Imports.test_translation_resume。BM25 的可选同义提示位于 backend/app/search_aliases.json，只用于检索。
