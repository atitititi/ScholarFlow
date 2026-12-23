# ScholarFlow OCR

FastAPI 在 WSL 直接调用 PaddlePaddle 的 PP-StructureV3。进程启动时加载一次模型，启用版面、表格和公式识别。无需启动 vLLM。

## 启动

当前机器的 WSL Ubuntu 已配置好 Python 3.11 虚拟环境。若 8081 已有服务，先通过 /health 确认后端，避免重复启动。

```bash
# 在 WSL 中进入 ScholarFlow 仓库根目录
source ~/ppstructure/.venv/bin/activate
python -m ocr.main
```

首次搭建 NVIDIA GPU 环境时，在已激活的独立 Python 3.11 环境中安装依赖。

```bash
python -m pip install paddlepaddle-gpu==3.3.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
python -m pip install -r ocr/requirements.txt
```

默认 OCR_HOST=127.0.0.1、OCR_PORT=8081、OCR_DEVICE=gpu:0。支持旧的 GLM_OCR_HOST、GLM_OCR_PORT。使用单进程避免重复加载模型。首次运行会下载权重。PaddleX 3.8.0 的公式模块依赖 tokenizers 0.22.2 提供的 from_buffer。

## Windows 调用

```powershell
Invoke-RestMethod http://127.0.0.1:8081/health
curl.exe -F "file=@page.png" http://127.0.0.1:8081/ocr -o page.md
curl.exe -F "file=@table.png" http://127.0.0.1:8081/ocr/table -o table.md
curl.exe -F "file=@paper.pdf" "http://127.0.0.1:8081/ocr/pdf?start_page=7&end_page=7" -o output.md
```

/ocr 和 /ocr/pdf 支持以下任务。PDF 默认 200 DPI，最长边不超过 3508 像素。成功时直接下载 UTF-8 Markdown 附件，文件名沿用上传文件的主名。多页按页码合并，页间空一行。使用 python ocr/pdfocr.py 可将样例整篇保存到 output_ppstructure/原文件名.md。指定页码示例为 python ocr/pdfocr.py --start 7 --end 7 -o page7.md。

| task | Markdown 内容 |
|---|---|
| text（默认） | 整页 Markdown，含 HTML 表格。直接下载时图片以内嵌 PNG 保存。运行 pdfocr.py 时自动把图片写到 Markdown 旁的 imgs/ 目录并改为相对路径，移动文件时请带上该目录 |
| table | 所有已检测表格的 HTML，与 /ocr/table 相同 |
| formula | 独立公式区域的识别内容 |

未检测到指定区域时该页无正文。max_tokens 已弃用，不控制 Paddle 推理。/v1/chat/completions 只兼容单张 Base64 图片及 Text Recognition:、Table Recognition:、Formula Recognition: 三种提示词，不支持自由对话。

## 监控与测试

在 Windows 下运行 ./ocr/watch.ps1 或访问 GET /metrics。查看当前或最近一次任务的页码、渲染秒数、推理秒数、表格和公式数量。服务同时处理一个识别任务，忙时返回 503。

```bash
python -m pip install pytest
python -m pytest ocr/tests -q
```

## 定位原 PDF 页码

每页开始处有固定锚点（例如 `<a id="pdf-page-7"></a>`）和可见的页码链接。按 PDF 文件从 1 开始计数，封面也占一页。只导出部分页时仍保留原页码和原文档总页数。每个段落或表格属于上方最近的页码标记，跨页内容分别保留在所在页。

- 直接下载的 Markdown 请和原名 PDF 放在同一个目录。使用 `pdfocr.py` 时会自动计算从 Markdown 到源 PDF 的相对路径。
- 点击页码会打开带 `#page=7` 这类定位参数的 PDF 链接。能否直接翻页取决于阅读器是否支持该参数。
- 程序可在分段前按 `^<a id="pdf-page-(\d+)"></a>$` 逐行匹配，把捕获的页码赋给后续内容，直到下一个锚点。
