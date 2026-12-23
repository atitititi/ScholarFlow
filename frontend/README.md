# ScholarFlow 前端

默认使用个人电脑免登录版本。正式入口为 http://127.0.0.1:8093/ ，后端直接托管 frontend/dist。见 [完整部署和账号版切换](../docs/LOCAL_DEPLOY.md)。

在 frontend 目录用 Node 22 运行以下命令。

```sh
npm ci
npm run build
npm run dev -- --host 127.0.0.1
```

开发服务 http://127.0.0.1:5173/ 代理 /api 和 /reader 到 8093。保持后端和开发服务运行，在另一终端执行 npm run smoke，使用 Windows Edge 或 BROWSER_PATH 指向的 Chromium。上传测试会拦截请求，不写入实际文库。

星标、文件夹、要点按账户和浏览器站点分开。5173 和 8093 的本机设置彼此独立，日常请固定使用 8093。
