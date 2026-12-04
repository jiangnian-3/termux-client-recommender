# 推荐列表：AI 编程客户端通用必备 + 各客户端专用插件 / MCP / skill / 工具

- 搜索日期：2026-12-04；搜索工具：Parallel（web_search 为主，8 轮），来源见每项链接
- 面向：Termux 手机（Android 13、无 root），客户端 DSH、Codex、Pi、OpenCode、Claude Code（另有 Cursor、Gemini CLI 少量）
- 评分 1–5 分：5 = 必装级（多榜单交叉验证、星标/装机量双高、免费、手机能用）；4 = 强烈推荐；3 = 按需装；1–2 分的不进本表
- 免费/付费：只写搜索时能确认的；写“免费”的指本体免费，部分要自己提供 API key 或账号
- Termux 适配：不要图形界面、不要现场编译的；需要浏览器的注明要系统 Chromium（手机已有无头 Chromium 133）
- 链接按搜索结果整理，GPT 建插件时要逐个打开核对，错了以官方仓库为准
- 已装的 74 项一律不重复推荐，见文末“已有”区
- 综合：2026-12-04，Parallel 8 轮搜索 + Grok 回复综合；Grok 新增 7 项（已并入各区），其余与 Parallel 结果重合，不重复计
- 数量控制：MCP 别一次开太多，每个工具 schema 都占上下文，先开 3–5 个核心

## 通用前五名

1. **Superpowers**（skill，obra/superpowers，约 32 万星，100 万+安装）——5 分：全套开发方法论，一装就管计划、TDD、调试、评审
2. **GitHub MCP Server**（MCP，官方，约 3.5 万星）——5 分：PR、issue、Actions 全接进来，远程托管不用本地装
3. **mattpocock/skills**（skill，约 32 万星）——5 分：日常工程 skill 合集，TDD、评审、排错全是高频项
4. **Playwright MCP**（MCP，微软，约 4 万星，周下载 1070 万）——5 分：真浏览器验 UI，装机量全场第一
5. **addyosmani/agent-skills**（skill，约 11 万星）——5 分：25 个 skill + 9 个命令，覆盖完整开发生命周期

并列 5 分：anthropics/skills（官方 skill 库，frontend-design 单项 100 万+安装）、ponytail（约 20 万星，写最少代码的纪律）

---

## 一、通用必备（跨客户端都适用）

### MCP（12 项）

- **GitHub MCP Server**（MCP，适用：全部，免费，需 GitHub token，5/5）——官方服务器：仓库、issue、PR、代码搜索、Actions。推荐理由：所有榜单第一共识，远程托管版 `https://api.githubcopilot.com/mcp/` 不用本地装；工具面大，用 `--toolsets` 缩到要用的几组、只读任务开 `--read-only`。链接：https://github.com/github/github-mcp-server
- **Playwright MCP**（MCP，适用：全部，免费，5/5）——微软官方：真浏览器操作（打开、点击、填表、截图），让 agent 自己验改完的页面。推荐理由：周下载 1070 万次，装机量第一；手机上用系统 Chromium，走 `--executable-path`；社区另有 termux-playwright、playwright-termux 等适配，稳定性需自己测。链接：https://github.com/microsoft/playwright-mcp
- **Serena**（MCP，适用：全部，免费，4/5）——语义代码检索和编辑，像给 agent 配了个 IDE：符号查找、重构、大仓库导航。推荐理由：约 3.1 万星，多榜单前排；大仓库必备。用 `uvx` 跑，Termux 可用。链接：https://github.com/oraios/serena
- **Chrome DevTools MCP**（MCP，适用：全部，免费，4/5）——Chrome 官方：调 live 页面、看网络请求、性能 trace、console 报错。推荐理由：约 5.8 万星；调前端慢页、失败请求、console 错的首选；手机上接系统 Chromium，`--slim` 模式省上下文。链接：https://www.npmjs.com/package/chrome-devtools-mcp
- **Sentry MCP**（MCP，适用：全部，免费额度，OAuth，4/5）——官方托管：生产报错和堆栈直接进修复循环。推荐理由：从真实报错出发修 bug，不靠猜；有免费额度。链接：https://github.com/getsentry/sentry-mcp
- **Desktop Commander**（MCP，适用：全部，免费，4/5）——文件、进程、自动化操作合集。推荐理由：mcphq 月装机 65 万次排第一，2026-09-29 仍在提交；命令 `npx -y @wonderwhy-er/desktop-commander`。链接：https://github.com/wonderwhy-er/desktop-commander
- **MCP Toolbox for Databases**（MCP，适用：全部，免费，4/5）——Google 官方：一个服务器接多种数据库，支持只读模式。推荐理由：约 1.7 万星；有数据库工作的唯一必备。链接：https://github.com/googleapis/mcp-toolbox-sdk
- **Supabase MCP**（MCP，适用：全部，免费额度，OAuth，4/5）——托管 Postgres + auth + Edge Functions，支持 read_only。推荐理由：官方出品，数据库、登录、云函数一次接齐；Codex 有官方插件可一键装。链接：https://github.com/supabase-community/supabase-plugin
- **Exa MCP**（MCP，适用：全部，免费额度，需 API key，3/5）——Exa 搜索：技术内容检索。推荐理由：多榜单常客；但 Parallel 已装，Exa 只是备选，没 Parallel 时再装。链接：https://github.com/exa-labs/exa-mcp-server
- **Firecrawl MCP**（MCP，适用：全部，免费档/免 key 档，3/5）——抓取和爬取网页。推荐理由：多榜单常客；同样是 Parallel 已装后的备选。链接：https://github.com/mendableai/firecrawl-mcp-server
- **n8n-MCP**（MCP，适用：全部，免费，3/5）——n8n 自动化工作流。推荐理由：约 2.3 万星；只有在用 n8n 时才装。链接：https://github.com/czlonkowski/n8n-mcp
- **modelcontextprotocol/servers 参考实现**（MCP，适用：全部，免费，3/5）——官方参考服务器合集：Filesystem / Fetch / Git / Memory / Sequential Thinking / Time 等基础能力。推荐理由：协议官方参考、轻量、纯 Node/stdio 好跑；但部分与客户端内置工具重叠，只给缺这些能力的客户端开（DSH、Pi 优先），Claude Code、Codex 没必要。链接：https://github.com/modelcontextprotocol/servers

### Skill（12 项）

- **Superpowers**（skill，适用：Claude Code、Codex 等支持 skill 的客户端，免费，5/5）——obra/superpowers：从头脑风暴、定稿 spec、实施计划到子代理 TDD 执行和代码评审的完整方法，15 个 skill + hooks。推荐理由：约 32 万星、100 万+安装，Claude Code 插件榜第一；装一个等于装一套开发流程。链接：https://github.com/obra/superpowers
- **mattpocock/skills**（skill，适用：同上，免费，5/5）——Matt Pocock 的日常工程 skill 合集。推荐理由：约 32 万星；其中 tdd（48 万+安装）、code-review、diagnosing-bugs、prototype、triage 都是高频刚需，纯 Markdown、手机直接能用。链接：https://github.com/mattpocock/skills
- **addyosmani/agent-skills**（skill，适用：同上，免费，5/5）——Addy Osmani 的生产级工程 skill：25 个 skill + 9 个命令，覆盖开发生命周期。推荐理由：约 11 万星；成体系、按需加载。链接：https://github.com/addyosmani/agent-skills
- **anthropics/skills**（skill，适用：同上，免费，5/5）——Anthropic 官方 skill 库。推荐理由：frontend-design 单项 100 万+安装（做 UI 不像 AI 生成的）；另有文档、表格、幻灯片、PDF 等官方 skill。链接：https://github.com/anthropics/skills
- **ponytail**（skill，适用：同上，免费，5/5）——DietrichGebert：逼 agent 写最少代码、复用现有代码和标准库，附评审和审计命令。推荐理由：约 20 万星；OpenCode 插件榜第一；和 Superpowers 互补（一个管流程、一个管克制）。链接：https://github.com/DietrichGebert/ponytail
- **caveman**（skill，适用：同上，免费，4/5）——juliusbrussee：回复变短、工具输出变小，省 token、省时间。推荐理由：约 12 万星；会话一长就值回票价。链接：https://github.com/juliusbrussee/caveman
- **vercel-labs/agent-skills**（skill，适用：同上，免费，4/5）——Vercel 官方：vercel-react-best-practices（95 万安装）、web-design-guidelines（93 万安装）、agent-browser（170 万安装，真浏览器操作）。推荐理由：React 和前端规范两项是装机量前排；agent-browser 给 agent 一个能用的浏览器。注意：同仓库的 find-skills 已装，只装另外三项。链接：https://github.com/vercel-labs/agent-skills
- **cloudflare/security-audit-skill**（skill，适用：同上，免费，4/5）——Cloudflare 官方：多阶段安全审计，结论逐条验证。推荐理由：约 6.4 万星；合入代码前扫一遍。链接：https://github.com/cloudflare/security-audit-skill
- **unslop**（skill，适用：同上，免费，4/5）——heydamir：把 vibe 出来的 UI 改成像设计过的。推荐理由：和 Frontend Design 同方向、更轻；做界面必备。链接：https://github.com/heydamir/unslop
- **archify**（skill，适用：Claude Code、Codex、DSH 等，免费，4/5）——tt-a1i/archify：从描述或代码库生成可交互的架构图、时序图、数据流图。推荐理由：约 9.4 万星；DSH 榜单上也是高分项。链接：https://github.com/tt-a1i/archify
- **claude-mem**（skill，适用：Claude Code，免费，3/5）——给 Claude Code 的本地记忆。推荐理由：多榜单前排；但 Supermemory 已装（supermemory-cli skill），只有想要纯本地记忆时再装。链接：https://github.com/thedotmack/claude-mem
- **last30days-skill**（skill，适用：同上，免费，3/5）——mvanhorn：跨 Reddit、X、YouTube、HN 和全网做主题调研。推荐理由：约 6.7 万星；做调研、找资料时用。链接：https://github.com/mvanhorn/last30days-skill

### 工具 / 跨客户端（3 项）

- **SkillSpector**（工具，适用：Claude Code、Cursor、VS Code，免费，4/5）——NVIDIA 出品：装 skill / MCP 前先扫一遍，查恶意模式、提示词注入和数据泄露。推荐理由：约 2.8 万星；装第三方东西前的安全门。链接：https://github.com/NVIDIA/SkillSpector
- **skillshare**（工具，适用：全部 CLI 客户端，免费，4/5）——runkids：一条命令把 skill、agent、MCP、插件同步到所有 AI CLI 工具。推荐理由：多客户端用户（就是你）省事的核心工具；约 3459 星。链接：https://github.com/runkids/skillshare
- **billion-context**（插件，适用：Pi、OpenCode、Codex、Claude Code，免费，4/5）——上下文压缩：小上下文窗口够用、token 省约 5 倍、单会话可跑上月。推荐理由：pi.dev 月下载 380 万次；上下文一紧张就值。链接：https://pi.dev/packages

### 不适合 Termux 的（注明，不计入推荐）

- codebase-memory-mcp（约 4.9 万星）：C 写的，需现场编译——违反不编译的规矩，不装
- MCP for Blender（约 3.5 万星）：要桌面版 Blender，手机上没有
- Filesystem / Git / Fetch / Sequential Thinking：和各客户端内置工具重复，白占上下文

---

## 二、Claude Code 专属（官方插件市场 claude-plugins-official，539 个插件）

安装方式：会话里 `/plugin install 名字@claude-plugins-official`。另见通用区：Superpowers、Context7、ponytail、Caveman 在 Claude Code 里也是以插件形式安装，不重复列。

- **Frontend Design**（插件，Anthropic 官方，免费，5/5）——做 UI 不像 AI 生成的。推荐理由：官方市场安装量第一（113 万次）；做界面必装。链接：https://claude.com/plugins
- **Code Review**（插件，Anthropic 官方，免费，5/5）——多 agent 并行审 PR，结论按置信度打分过滤误报。推荐理由：安装量 43.8 万次；合入前过一遍。链接：https://claude.com/plugins
- **Security Guidance**（插件，Anthropic 官方，免费，5/5）——安全评审和加固建议。推荐理由：和 Code Review 搭档，一个管质量、一个管安全。链接：https://claude.com/plugins
- **Code Simplifier**（插件，Anthropic 官方，免费，4/5）——把复杂代码改简单。推荐理由：安装量 34.6 万次；清旧代码、降复杂度。链接：https://claude.com/plugins
- **Feature Dev**（插件，Anthropic 官方，免费，4/5）——按步骤做功能：先探代码库、再定架构、再评审质量。推荐理由：不熟悉的仓库里做大功能时用。链接：https://claude.com/plugins
- **Commit Commands**（插件，Anthropic 官方，免费，4/5）——规范提交流程。推荐理由：提交信息和流程一次管好。链接：https://claude.com/plugins
- **LSP 语言服务包**（插件，Anthropic 官方，免费，4/5）——TypeScript LSP、pyright-lsp、gopls-lsp、rust-analyzer-lsp 等：真诊断、跳转定义、找引用，写错类型当场修。推荐理由：多份实测里的“安静赢家”；手机上按需只装要用的语言，语言服务本身较重。链接：https://claude.com/plugins
- **Playwright**（插件，微软，免费，4/5）——见通用区 Playwright MCP，Claude Code 里插件形式安装，装机量 31.9 万次。链接：https://claude.com/plugins
- **Chrome DevTools MCP**（插件，免费，4/5）——见通用区，Claude Code 里插件形式安装；手机上接系统 Chromium。链接：https://claude.com/plugins
- **GitHub**（插件，官方，免费，4/5）——见通用区 GitHub MCP，Claude Code 里插件形式安装。链接：https://claude.com/plugins
- **Hookify**（插件，Anthropic 官方，免费，3/5）——按描述生成自定义 hooks。推荐理由：想给 Claude Code 加自动化时用。链接：https://claude.com/plugins
- **Ralph Loop**（插件，免费，4/5）——自主循环执行任务（原 ralph-wiggum，已改名 ralph-loop）。推荐理由：长任务自己循环跑。链接：https://claude.com/plugins
- **Skill Creator**（插件，Anthropic 官方，免费，3/5）——写自己的 skill 并做性能测试和方差分析。推荐理由：要自制 skill 时用。链接：https://claude.com/plugins
- **Compound Engineering**（插件，免费，3/5）——复合工程工作流。推荐理由：多榜单前排。链接：https://claude.com/plugins
- **Semgrep**（插件，免费额度，3/5）——安全扫描。推荐理由：官方市场在列；要账号。链接：https://claude.com/plugins
- **Linear**（插件，免费额度，需 Linear 账号，3/5）——issue 跟踪、状态同步。推荐理由：用 Linear 管项目时装。链接：https://claude.com/plugins
- **Vercel**（插件，需 Vercel 账号，3/5）——部署。推荐理由：用 Vercel 发布时装。链接：https://claude.com/plugins
- **Browser Harness**（插件，免费，3/5）——让 Claude Code 用你自己登录好的 Chrome。推荐理由：约 1.8 万星；手机上要接系统 Chromium，不一定顺，排后。链接：https://github.com/browserharness/browser-harness
- **claude-plugins-community**（插件市场，免费，3/5）——社区插件市场。推荐理由：官方市场之外的社区来源，按需挑，质量参差、装前看星标和最近更新。链接：https://code.claude.com/docs/en/plugins/anthropic-marketplaces
- **Notion / Postman / Firebase 官方插件**（插件，按需，免费额度，3/5）——把文档、API 管理、后端服务接进 Claude Code。推荐理由：官方或合作伙伴维护；只在用对应服务时装。链接：https://claude.com/plugins

---

## 三、Codex 专属（官方插件目录，CLI 里 `/plugins` 浏览安装）

Codex 插件把 skill、app 集成、MCP 打包成一个可复用的工作流。另见通用区：GitHub、Context7、Playwright、Sentry、Supabase 等 MCP 在 Codex 里都能直接加。

- **Codex Security**（插件，OpenAI 官方，免费，4/5）——扫授权代码、确认可疑漏洞是否属实。推荐理由：OpenAI 官方点名的第一个例子。链接：https://developers.openai.com/codex/plugins
- **Gmail**（插件，OpenAI 官方，免费，需 Google 账号，3/5）——读和管理 Gmail。推荐理由：官方集成；要绑 Google 账号。链接：https://developers.openai.com/codex/plugins
- **Google Drive**（插件，OpenAI 官方，免费，需 Google 账号，3/5）——Drive、Docs、Sheets、Slides。推荐理由：官方集成；要绑 Google 账号。链接：https://developers.openai.com/codex/plugins
- **Slack**（插件，OpenAI 官方，免费，需 Slack，3/5）——汇总频道、起草回复。推荐理由：官方集成。链接：https://developers.openai.com/codex/plugins
- **Sites**（插件，OpenAI 官方，免费，3/5）——创建并部署托管网站、网页应用、游戏。推荐理由：官方集成；要出东西时用。链接：https://developers.openai.com/codex/plugins
- **CodeRabbit**（插件，免费额度，4/5）——PR 前审一遍自己的改动。推荐理由：多榜单推荐；要装 CodeRabbit CLI。安装：`/plugins` 里搜 CodeRabbit。链接：https://graphify.com/blog/best-codex-plugins
- **Greptile**（插件，免费额度，4/5）——读 PR 评审、审分支。推荐理由：多榜单推荐。安装：`codex plugin marketplace add greptileai/skills`。链接：https://github.com/greptileai/skills
- **Sentry**（插件，免费额度，4/5）——见通用区；Codex 插件：`codex plugin marketplace add getsentry/plugin-codex`。链接：https://github.com/getsentry/plugin-codex
- **Linear**（插件，免费额度，需 Linear 账号，4/5）——见通用区；`codex mcp add linear` 或 `/plugins` 安装。链接：https://graphify.com/blog/best-codex-plugins
- **Supabase**（插件，免费额度，4/5）——见通用区；`npx plugins add supabase-community/supabase-plugin` 或 `/plugins` 安装。链接：https://github.com/supabase-community/supabase-plugin
- **Vercel**（插件，需 Vercel 账号，3/5）——构建和部署。安装：`/plugins` 里搜 Vercel。链接：https://graphify.com/blog/best-codex-plugins
- **Cloudflare**（插件，需 Cloudflare 账号，3/5）——构建和部署到边缘。安装：`/plugins` 里搜 Cloudflare。链接：https://graphify.com/blog/best-codex-plugins
- **Neon**（插件，免费额度，3/5）——托管 Postgres 数据库。推荐理由：数据库工作时用。链接：https://scrimba.com/articles/best-codex-plugins-2026
- **Figma**（插件，需 Figma 账号，3/5）——设计稿进代码。推荐理由：有设计稿要还原时用。链接：https://scrimba.com/articles/best-codex-plugins-2026
- **Mermaid Chart**（插件，免费，3/5）——校验 Mermaid 语法、渲染 SVG、可缩放预览。推荐理由：图要反复改时用；Mermaid 源码可直接贴 README。链接：https://scrimba.com/articles/best-codex-plugins-2026
- **Scrimba Explain**（插件，免费，3/5）——把 PR、代码库或概念转成带代码幻灯片的讲解视频。推荐理由：代码写完要给别人讲明白时用；MCP `scrimba.com/explain/mcp` 不用 API key。链接：https://scrimba.com/articles/best-codex-plugins-2026
- **Graphify**（插件，免费，3/5）——大代码库。推荐理由：多榜单推荐。链接：https://graphify.com/blog/best-codex-plugins
- **OpenAI Codex skills**（skill，OpenAI 官方，免费，3/5）——官方 skill 目录（例如处理 GitHub 评审意见）。推荐理由：官方出品，按需取。链接：https://aiteamguide.com/hub/codex
- **MarkItDown MCP**（MCP，微软，免费，3/5）——文档转 Markdown。推荐理由：读各种文档时用。链接：https://github.com/microsoft/markitdown
- **Puppeteer MCP**（MCP，官方参考实现，免费，3/5）——浏览器自动化（导航、点击、截图、抓取）。推荐理由：Playwright 的轻量备选。链接：https://github.com/modelcontextprotocol/servers
- **OpenAI Docs MCP / skill-installer 入口**（MCP / skill，OpenAI 官方，免费，3/5）——Codex 的官方文档搜索入口和 curated skill 安装。推荐理由：原生集成，配 MCP 或拉 skill 时照官方文档走。链接：https://developers.openai.com/codex/mcp
- **MDX-Tom/gpt-instruct**（指令库，免费，3/5，已装）——针对 GPT 系列的 Codex 破甲提示词 + 评测工具链。推荐理由：公开项目里唯一有 GPT-6.2 评测读数的；用 Codex 官方配置机制部署，不改二进制。注意：已发布版只到 GPT-6 Astra/6.1 Sol，6.2 提示词未发布，只有评测读数；README 提醒破甲有账号风险，建议日抛账号。安装：`git clone https://github.com/MDX-Tom/gpt-instruct.git && cd gpt-instruct && python3 codex-instruct.py --apply --version gpt-6-v2-rc1`。已装：手机 Codex 已部署 gpt-6-astra-v2-rc1（2026-12-04）。链接：https://github.com/MDX-Tom/gpt-instruct

---

## 四、Pi 专属（pi.dev 官方包目录，5000+ 个包，`pi install npm:<包名>`）

- **pi-web-access**（插件，免费，5/5）——联网搜索、抓网页、克隆 GitHub 仓库、PDF 提取、YouTube 理解、本地视频分析；支持 Parallel、Tavily、Firecrawl 等。推荐理由：月下载 120 万次，Pi 目录前排；你本来就用 Parallel 搜东西，这个直接接进来。安装：`pi install npm:pi-web-access`。链接：https://pi.dev/packages
- **pi-mcp-adapter**（插件，免费，4/5）——给 Pi 接 MCP 的适配器扩展。推荐理由：月下载 230 万次，目录第一；但你的 Pi 已能连 MCP（mcp.json 里已有 3 个），装前先确认是不是已经有了、别重复装。安装：`pi install npm:pi-mcp-adapter`。链接：https://pi.dev/packages
- **pi-mcp-extension**（插件，免费，4/5）——全功能轻量 MCP 扩展：stdio、SSE、Streamable HTTP、OAuth 2.1。推荐理由：月下载 60 万次；和上面那个二选一，别两个都装。安装：`pi install npm:pi-mcp-extension`。链接：https://pi.dev/packages
- **modern-web-guidance**（插件，免费，4/5）——paulirish 出品：让 agent 跟上最新 web 最佳实践。推荐理由：月下载 110 万次。安装：`pi install npm:modern-web-guidance`。链接：https://pi.dev/packages
- **pi-context-engine**（插件，免费，4/5）——语义代码上下文：tree-sitter 索引 + 混合向量/BM25 检索 + 跨会话记忆，全本地。推荐理由：大项目里找代码准；本地跑不依赖外部服务。安装：`pi install npm:pi-context-engine`。链接：https://pi.dev/packages
- **pi2dsh**（插件，免费，4/5）——桥接 Pi 和 DSH：把 Pi 扩展当 DSH 插件跑，附 Pi 到 DSH 的 MCP 配置翻译。推荐理由：你两边都用，这个直接打通；月下载 5400 次。安装：`pi install npm:pi2dsh`。链接：https://pi.dev/packages
- **pi-runinfra**（插件，免费，4/5）——RunInfra 模型供应商：DeepSeek V4.1 Flash、GLM 5.3 Flash、Nemotron 3.5、Qwen3.8。推荐理由：免费模型直供 Pi，正好是你找免费模型的路子。安装：`pi install npm:pi-runinfra`。链接：https://pi.dev/packages
- **not-enough-retry**（插件，免费，3/5）——让 Pi 内置重试覆盖所有非永久性供应商报错。推荐理由：Casa 503 这类瞬时错经常杀 Pi，这个专治它。安装：`pi install npm:not-enough-retry`。链接：https://pi.dev/packages
- **pi-knowledge**（插件，免费，3/5）——本地优先的 RAG 知识库：混合代码/文档搜索、重排、诊断、大项目索引。推荐理由：本地跑；大项目知识库用。安装：`pi install npm:pi-knowledge`。链接：https://pi.dev/packages
- **pi-docparser**（插件，免费，3/5）——本地文档理解：document_parse、document_search、document_screenshot，附 skill。推荐理由：读 docx/pdf/pptx/xlsx 这类文档时用。安装：`pi install npm:pi-docparser`。链接：https://pi.dev/packages
- **pi-todo**（插件，免费，3/5）——持久可见的 todo 跟踪：任务工具 + 依赖边 + 状态栏。推荐理由：长任务不断线。安装：`pi install npm:pi-todo`。链接：https://pi.dev/packages
- **@tintinweb/pi-tasks**（插件，免费，3/5）——Claude Code 风格的任务跟踪和协调。推荐理由：和上面那个二选一。安装：`pi install npm:@tintinweb/pi-tasks`。链接：https://pi.dev/packages
- **pi-observability**（插件，免费，3/5）——Pi 会话实时看板：token、花费、速度、运行时间、git 统计、上下文用量。推荐理由：花了多少 token 一眼看到。安装：`pi install npm:pi-observability`。链接：https://pi.dev/packages
- **@hcflabs/pi-memory**（插件，免费，3/5）——自动管理的 Markdown 记忆（MEMORY.md / USER.md），附冻结会话快照。推荐理由：但 Supermemory 已装，只有想要纯本地文件记忆时再装。安装：`pi install npm:@hcflabs/pi-memory`。链接：https://pi.dev/packages
- **@hcflabs/pi-advisor**（插件，免费，3/5）——每次 Pi 跑完后由第二模型复核，给分级意见。推荐理由：重要活多一道检查。安装：`pi install npm:@hcflabs/pi-advisor`。链接：https://pi.dev/packages
- **pi-handoff**（插件，免费，3/5）——handoff 命令扩展。推荐理由：会话之间交接用。安装：`pi install npm:pi-handoff`。链接：https://pi.dev/packages
- **mcp-gway**（插件，免费，3/5）——一个 MCP 入口接所有服务器。推荐理由：服务器多了以后收拢。安装：`pi install npm:mcp-gway`。链接：https://pi.dev/packages
- **pi-command-hooks**（插件，免费，3/5）——在 Pi 里跑 Codex / Claude Code 风格的命令 hooks。推荐理由：想加自动化时用。安装：`pi install npm:pi-command-hooks`。链接：https://pi.dev/packages
- **pi-compaction-continue**（插件，免费，3/5）——压缩后或卡住时推 Pi 继续。推荐理由：长会话压缩后断续时用。安装：`pi install npm:@badliveware/pi-compaction-continue`。链接：https://pi.dev/packages
- **herdr-orchestra**（插件，免费，3/5）——把 Claude Code、Codex、OpenCode、Amp、Pi 编成一个队：主脑定计划、多人写、评审检查，最后出一个 PR。推荐理由：你多客户端全有，这个正好管起来。安装：`pi install npm:herdr-orchestra`。链接：https://pi.dev/packages
- **pi-code**（插件，免费，4/5）——让 Pi 直接读现有 `.claude/` 配置（规则、技能、MCP、hooks 等），并补上 todo/checkpoint/web search 等。推荐理由：桥接 Claude 生态到 Pi，减少重复配置。安装：`pi install npm:pi-code`。链接：https://www.npmjs.com/package/pi-code

---

## 五、OpenCode 专属（opendock.net / opencode.im 榜单，`opencode plugin add <包名>`）

另见通用区：Ponytail（opendock 榜第一）、Context7（已装）。

- **oh-my-opencode**（插件，免费，5/5）——agent 编排 + 打包 skill 的全套。推荐理由：opencode.im 榜第一（约 7.1 万星、月下载 20 万次）。安装：`opencode plugin add oh-my-opencode`。链接：https://opencode.im/rankings
- **oh-my-opencode-slim**（插件，免费，5/5）——上面那个的精简版：轻量 agent 编排。推荐理由：opendock 评分 91、月下载约 5 万次；手机上优先装精简版，省资源。安装：`opencode plugin add oh-my-opencode-slim`。链接：https://www.opendock.net/plugins
- **opencode-hooks**（插件，免费，4/5）——只要 oh-my-opencode 的 hooks，不要它的 agent / 工具 / MCP。推荐理由：约 7.1 万星；只想加 hooks 时用。安装：`opencode plugin add opencode-hooks`。链接：https://awesome-market.github.io/awesome-opencode-plugins
- **@plannotator/opencode**（插件，免费，4/5）——可视化注释的互动计划评审。推荐理由：约 1.6 万星、月下载约 3.8 万次、opendock 评分 92；计划评审时用。安装：`opencode plugin add @plannotator/opencode`。链接：https://www.opendock.net/plugins
- **@openviking/opencode-plugin**（插件，免费，4/5）——OpenViking 仓库检索 + 长期记忆。推荐理由：约 4.3 万星、opendock 评分 89。安装：`opencode plugin add @openviking/opencode-plugin`。链接：https://www.opendock.net/plugins
- **Dcp**（插件，免费，4/5）——从对话上下文里剪掉过时工具输出，省 token。推荐理由：月下载约 6.5 万次、opendock 评分 88；长会话省钱。安装：`opencode plugin add @tarquinen/dcp`。链接：https://www.opendock.net/plugins
- **skillshare**（插件，免费，4/5）——见通用区：一条命令把 skill、agent、MCP、插件同步到所有 AI CLI 工具。安装：`opencode plugin add skillshare`。链接：https://github.com/runkids/skillshare
- **paseo**（插件，免费，3/5）——从桌面和手机编排多个编程 agent。推荐理由：约 2.6 万星；手机上管多个 agent 时用。安装：`opencode plugin add paseo`。链接：https://awesome-market.github.io/awesome-opencode-plugins
- **agent-of-empires**（插件，免费，3/5）——从 TUI 或网页管多个 Claude Code、OpenCode agent，手机上也能用；还支持 Codex、Gemini、Pi、Copilot。推荐理由：约 5158 星；多客户端放一起管。链接：https://awesome-market.github.io/awesome-opencode-plugins
- **Claude Smart**（插件，免费，3/5）——自我改进插件（Claude Code、Codex、OpenCode 通用）：把纠正和成功的工作流变成偏好和 skill。推荐理由：越用越顺。链接：https://www.opendock.net/plugins
- **opencode-exa-search**（插件，免费额度，3/5）——Exa 搜索接进 OpenCode。推荐理由：opencode.im 人气榜前排；但 Parallel 已装，只是备选。链接：https://opencode.im/rankings
- **opencode-windows-scheduler**（插件，免费，MIT，3/5）——本地优先的 OpenCode 任务调度：cron、DAG 流水线、矩阵扇出、质量门。推荐理由：定时任务多的用户用。链接：https://opencode.im/
- **opencode-gearbox**（插件，免费，3/5）——给每个提示和子代理自动挑推理强度和最便宜的模型。推荐理由：省模型钱。链接：https://opencode.im/
- **opencode-model-quick-switch**（插件，免费，3/5）——终端侧栏一键切换模型。推荐理由：多模型来回切时用。链接：https://opencode.im/
- **Magpie Marvis**（插件，免费，需 QQ/微信登录，3/5）——腾讯 Marvis 网关：DeepSeek V4 Pro/Flash、Claude、GPT，不用贴 API key，QQ 或微信登录就行。推荐理由：月下载 1.7 万次；想走免费网关时用。链接：https://www.opendock.net/plugins
- **Rsshub**（MCP，免费，3/5）——RSS 订阅源接进 agent。推荐理由：约 4.7 万星、月下载约 14 万次、opendock 评分 97；要追 RSS 时装。链接：https://www.opendock.net/plugins
- **@archcore/opencode-plugin**（插件，免费，3/5）——给 OpenCode 加文档/计划/审查相关命令与 MCP。推荐理由：官方文档有示例，安装简单；特定工作流才需要。安装：`opencode plugin add @archcore/opencode-plugin`。链接：https://www.npmjs.com/package/@archcore/opencode-plugin

注：Qoder Auth、Trae Auth（Qoder / Trae 订阅接进 OpenCode，含免费档）按需装，要对应订阅；cc-switch 是桌面应用，手机 Termux 不适用，不推荐。

---

## 六、DSH 专属（dsh.pub 2.3 万插件、dsharness.org 1.6 万已验证插件、awesome-dsh-plugins-2026 收录 352 个项目）

DSH 是小众客户端，榜单以 dsh.pub 精选、dsharness.org 验证列表、awesome-dsh-plugins-2026 为主。另见通用区：archify（在 DSH 里也是高分 skill）。

- **dsh-market**（插件，免费，5/5）——DSH 内置可视化插件市场：浏览、搜索、一键安装。推荐理由：约 1.3 万星；这是装 DSH 插件的主入口，先装它再找别的。链接：https://dsharness.org/plugins
- **dsh-purge**（插件，免费，4/5）——社区维护版：宿主兼容检查、状态诊断、提示词管理、更新、本机备份回滚。推荐理由：约 1.1 万星；注意和已装的 dsh-history-purge 不是同一个（那个只清历史，这个是整机维护）。链接：https://dshhub.dev/plugins
- **dsh-cc-tui**（插件，免费，4/5）——Claude Code 风格的全屏终端入口，接 DSH agent。推荐理由：dsh.pub 精选，173 星；喜欢终端全屏操作时用。链接：https://dsh.pub/en/
- **@anionex/dsh-vision-toolkit**（插件，免费，4/5）——DSH 原生视觉：图片问答、OCR、定位、UI 还原、像素对比。推荐理由：dsh.pub 精选，141 星；要看图时用。链接：https://dsh.pub/en/
- **dsh-skill-mcp-panel**（插件，免费，4/5）——网页设置面板：集中管 DSH 的 skill 和 MCP 服务器。推荐理由：154 星；skill 和 MCP 多了以后靠它管。链接：https://github.com/Fishquito7/dsh-skill-mcp-panel
- **@nagi-ovo/dsh-visualize**（插件，免费，4/5）——在对话里渲染可交互 HTML 片段。推荐理由：dsh.pub 精选，28 星；要出可视化结果时用。链接：https://dsh.pub/en/
- **@nanmicoder/dsh-agent-teams**（插件，免费，3/5）——多 agent 小队协作：队长、队员、带依赖的任务、消息。推荐理由：dsh.pub 精选，62 星。链接：https://dsh.pub/en/
- **CreatPPT**（插件，免费，3/5）——在 agent 工作区做网页演示文稿，导出可编辑的 PowerPoint。推荐理由：148 星；要出 PPT 时用。链接：https://github.com/jqueryscript/awesome-dsh-plugins
- **@eduwork/dsh-literature**（插件，免费，3/5）——查 DBLP 和 arXiv、拿 BibTeX 引用、读论文全文。推荐理由：458 星；写论文、查文献时用。链接：https://dshopen.org/
- **@y1x1n/dsh-prompt-optimizer**（插件，免费，3/5）——提示词优化。推荐理由：dshmarket 上榜；写提示词时用。链接：https://dshopen.org/
- **dsh-harbor**（插件，免费，3/5）——已装插件的能力清单 + 可选升级预检。推荐理由：和盘点工具思路一样（查已装了什么）；装得多以后用它盘点。链接：https://github.com/Herdeny/awesome-dsh-plugins-2026
- **Tencent/BrowserSkill**（skill，免费，4/5）——让 agent 用你真实登录的浏览器，不打断你工作。推荐理由：约 9663 星；手机上有无头 Chromium，接得上。链接：https://dshhub.dev/plugins
- **PicGo**（插件，免费，3/5）——图床上传，支持 60+ 图床服务。推荐理由：约 2.7 万星；要贴图时用。链接：https://dshhub.dev/plugins
- **@jiesou/dsh-opencode-zen-free-provider**（插件，免费，3/5）——OpenCode Zen 免费模型接进 DSH 当供应商。推荐理由：免费模型路子；月下载 2140 次。链接：https://dshopen.org/
- **dsh-web**（插件，免费，3/5）——DSH Web 插件聚合生态。推荐理由：约 9632 星。链接：https://dshhub.dev/plugins
- **MemOS**（skill，免费，3/5）——自进化记忆系统：超持久记忆、混合检索、跨任务复用 skill。推荐理由：约 1.2 万星；但 Supermemory 已装，只有想要另一套记忆时再装。链接：https://dshhub.dev/plugins
- **dsh-at-file**（插件，免费，3/5）——`@file` 提到工作区文件、把内容贴进提示。推荐理由：找文件、贴文件时省事。链接：https://github.com/HackSing/dsh-plugins
- **@skillroute/dsh-plugin**（插件，免费，3/5）——SkillRoute 的 skill 路由 + MCP 工具接进 DSH。推荐理由：41 星；skill 多了以后靠路由分发。链接：https://github.com/jqueryscript/awesome-dsh-plugins
- **next-ai-draw-io**（MCP，免费，3/5）——在 DSH 里画 draw.io 图：回复里的链接打开就是实时预览，可手改、每次 AI 改动都可恢复。推荐理由：约 3.7 万星；要画图时用，需 Node 18+，npx 首次下载。链接：https://dshpluginleaderboard.com/
- **open-design**（插件，免费，3/5）——DSH 设计插件。推荐理由：约 9 万星；做设计时用。链接：https://dshpacks.com/
- **planning-with-files**（插件，免费，3/5）——计划、发现、进度存成三个 Markdown 文件，每轮重新注入当前阶段。推荐理由：约 2.8 万星；长任务不断线。链接：https://dshpacks.com/
- **dsh-mcp-connector / dsh-mcp-apps**（插件，免费，4/5）——更好的 MCP 连接、工具发现、故障排查；MCP Apps 宿主。推荐理由：DSH 生态内下载量较高、持续更新。链接：https://dshopen.org/

### DSH 插件目录（找更多时从这里翻，不是单个推荐）

- dsh.pub——2.3 万可装插件，按星标排：https://dsh.pub/en/
- awesome-dsh-plugins-2026——352 个项目，中文维护，2026-11-27 更新：https://github.com/Herdeny/awesome-dsh-plugins-2026
- dsharness.org——3.9 万仓库索引，1.6 万已验证：https://dsharness.org/plugins
- dsh-plugin.org——2.9 万插件目录：https://dsh-plugin.org/plugins
- dshpacks.com——4514 个插件，每日同步：https://dshpacks.com/
- dshpluginleaderboard.com——1.7 万仓库排行：https://dshpluginleaderboard.com/
- dshhub.dev——733 个公开仓库：https://dshhub.dev/plugins
- dshopen.org（DSH Market）——可视化市场：https://dshopen.org/

---

## 七、其他客户端（只有特别好的才单列）

### Cursor（6 项；其余走通用 MCP：GitHub、Context7 已装、Playwright、Sentry、Supabase、Linear、Figma）

- **UI Craft**（插件，免费，4/5）——设计规则、评审 agent、写文件前先检查。推荐理由：HOL 榜首，421 星。链接：https://hol.org/blog/best-cursor-plugins-2026
- **spec-superflow**（插件，免费，4/5）——从定好的范围到记录、可验证的收尾。推荐理由：879 星，HOL 安全分 92。链接：https://hol.org/blog/best-cursor-plugins-2026
- **Mission Kit**（插件，免费，3/5）——带审批关卡的计划、先 staging 后生产的 git 流程。推荐理由：HOL 安全分 93。链接：https://hol.org/blog/best-cursor-plugins-2026
- **Assay**（插件，免费，3/5）——打开 agent 改过的页面、把每个控件都按一遍。推荐理由：109 星，HOL 安全分 95；验 UI 时用。链接：https://hol.org/blog/best-cursor-plugins-2026
- **agentmemory**（MCP，免费，3/5）——基于实测基准的持久记忆。推荐理由：约 3.1 万星；但 Supermemory 已装，只有想要另一套时再装。链接：https://mcpharbor.app/mcp-servers-for/cursor
- **context-mode**（工具，免费，3/5）——上下文管理。推荐理由：约 3.4 万星。链接：https://mcpharbor.app/mcp-servers-for/cursor

### Gemini CLI（2 项；其余走通用 MCP：GitHub、Context7 已装、Playwright、Chrome DevTools、Firecrawl、MCP Toolbox）

- **Penthera**（插件，免费，4/5）——离线安全检查：135 条可读规则扫仓库、依赖、MCP 配置和 skill，无账号、无遥测、无云服务。推荐理由：116 星，HOL 安全分 95；装第三方东西前先扫。安装：`gemini extensions install github.com/danoszz/penthera`。链接：https://hol.org/blog/best-mcp-server-plugins-2026
- **Revid**（插件，免费，3/5）——找近期爆款钩子、做短视频。推荐理由：视频方向唯一上榜的；只在做视频时装。安装：`gemini extensions install github.com/tmakersas/revid-skills`。链接：https://hol.org/blog/best-mcp-server-plugins-2026

---

## 八、已有（74 项，排除用，不重复推荐）

### MCP（8 项）

android-re-mcp、context7、deepwiki、dzmm、jadx-headless、jshook、parallel、rea

### Skill（21 项）

android-reverse-engineering、app-capture、app-re、dsh-doc、dzmm-verify、find-skills、kaggle-ghidra、kb-cloud-container、kb-edge-device、kb-exchange-ad、kb-gray-market、kb-java-deser、kb-java-web、kb-linux-priv、kb-triage、kb-web-cms、supermemory-cli、tui-workarounds、web-capture、web-re、x-post-reader

### 插件 / 扩展（35 项）

@aiwayds/dsh-llm-net-retry、@aiwayds/dsh-tui-pi、@deepseek-ai/dsh-base、@deepseek-ai/dsh-headless、@deepseek-ai/dsh-mcp-client、@deepseek-ai/dsh-prompt-custom、@deepseek-ai/dsh-web-app、@laoyuehanni/dsh-session-tools、@liustack/modlens、@rayadesu/dsh-window、@tuweizhi/dsh-session-delete、@xmoon76/dsh-pi-tui、awesome-pi-themes、dsh-context7-mcp、dsh-dc、dsh-fujiang-tools、dsh-history-purge、dsh-kb-match、dsh-mcp-connect、dsh-our-free-model、dsh-persona-switch、dsh-plugin-composer-align、dsh-plugin-tui、dsh-prompt-custom、dsh-reasoning-level、dsh-security、dsh-session-chat-share、dsh-session-tools、dsh-skills-anywhere、dsh-undici-timeout、git:github.com/edxeth/pi-subagents、npm:@palmtom/pi-models、npm:pi-session-history、pi-open-tui、pi-themes

### OpenCode（9 项，v1.1.0 新增）

agentrouter-* × 8、opencode -rs-guard

### Claude Code（1 项，v1.1.0 新增）

marketplace:claude-plugins-official

---

## 空区说明

- 没有完全空的区。最薄的是 **Gemini CLI 专属（2 项）**——它主要靠通用 MCP，专属插件生态还小
- **Windsurf / Zed** 没搜：不是他的客户端，本轮没覆盖
- Codex 的 Gmail / Google Drive / Slack 插件要绑对应账号；Linear / Vercel / Supabase 等要对应服务账号，装前先确认账号在手
- Grok 回复同样确认：DSH / Pi / OpenCode 专属高星插件少、Codex 独占插件少，价值主要在通用 MCP + skill；两份搜索结论一致
