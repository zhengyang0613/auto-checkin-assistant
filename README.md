# 自动签到助手 V1.2 复刻版（CheckinAssistant）

> 原程序：`自动签到助手V1.2.exe`（Qt 6 + WebView2 单文件桌面程序，内部名 CheckinAssistant 1.2.0）的源码级复刻。
> 本仓库用 **Python + PySide6（Qt 6）+ QtWebEngine** 重写宿主，**原版 5 段核心 JS 模板、QSS 样式表、界面文案原样保留**，功能与界面尽量做到 1:1。

![status](https://img.shields.io/badge/version-1.4.2-2563EB) ![python](https://img.shields.io/badge/python-3.10%2B-blue) ![platform](https://img.shields.io/badge/platform-Windows-lightgrey)

![主界面](docs/screenshot-main.png)

## 📥 下载安装（Windows 一键安装包）

**➡️ [下载最新版 Windows x64 安装包](https://github.com/zhengyang0613/auto-checkin-assistant/releases/latest)**（打开 Releases 页面，在 Assets 里点一下即可下载）

- 默认安装到 `D://CheckinAssistant`（没有 D 盘的电脑回落到系统程序目录），不占用 C 盘
- 安装向导里可勾选「创建桌面快捷方式」（默认已勾选），装完即可双击使用
- 安装包内置 Python、PySide6、QtWebEngine 全部依赖，目标电脑**不需要安装 Python**
- 开始菜单带「卸载 自动签到助手」，可干净卸载

### 🔄 应用内一键更新（v1.3.2 起）

![更新面板](docs/screenshot-update.png)

安装 v1.3.2 之后，**以后有新版本不用再手动下载安装包**：

- 程序启动时自动检查 GitHub 最新 Release（可点侧栏顶部版本号关闭「启动时检查更新」）
- 发现新版本：侧栏顶部的版本号会变成黄色。点击版本号展开更新操作，当前页面继续保留
- 版本浮层显示版本状态和发布入口：点 **「立即更新」** 即可：下载安装包（约 108 MB，落盘到 `data/updates/`）→ 校验大小与 SHA256 → 程序自动退出 → 静默覆盖安装到原目录 → 自动重启新版本，**账号、配置、签到记录、浏览器登录态全部保留**
- 「查看更新日志」直接打开对应 Release 页面；「检查更新」可随时重新检查
- 安装版支持原地覆盖更新；源码运行（`python main.py`）模式下按钮会变成「打开发布页下载」

### v1.4.1 版本回退

点击侧栏顶部版本号，再展开「版本回退」。从列表选择历史版本，点击「回退并重启」。列表只显示 v1.4.0 起、低于当前版本、且提供可校验 Windows 安装包的正式发布。v1.4.0 是第一个支持当前计划任务格式的版本。

回退在现有安装目录执行，继续使用原数据目录。覆盖前会把账号记录、加密登录快照、任务、运行记录和配置备份到数据目录下的 `rollback-backups/`。签到任务执行期间可以查看历史版本，任务结束后再执行回退。

### 🆕 v1.4.0 新增：首页 · 定时任务 · 运行日志

- **首页**（默认启动页）：「站点概览」列出每个站点的已登录账号数与今日签到状态（可「去查看」直达站点页、「一键签到已登录账号」），以及「任务与日志」概览。
- **定时任务**：计划任务列表（名称 / 类型 / 应用 / 执行条件 / 启用开关 / 运行·编辑·删除），支持按名称搜索和「全部 / 已启用 / 已停用」筛选，右上角「＋ 新建任务」。新建/编辑弹窗可选目标（某一站点，或「全部站点（一键签到已登录账号）」）、执行频率（每天 / 每周多选周一~周日 / 每月 1-31 多日期）、执行时间 HH:mm，并实时预览「执行条件 + 下次执行时间」。
- **运行日志**：计划触发 / 手动运行 / 开机签到每次执行都会生成一条记录（应用·任务 / 开始时间 / 触发方式 `[计划]…` `[手动]` `[开机]` / 运行结果 / 查看），支持搜索、按结果筛选、运行详情（各站点明细、耗时、错误信息、重新运行）、「运行错误处理」（失败统计、失败自动重试开关、重试最近失败任务）与清空日志，最多保留 500 条。

![定时任务](docs/screenshot-tasks.png)

![运行日志](docs/screenshot-runlogs.png)

> 版本检测集中在侧栏顶部的版本号浮层；原「设置 → 每日定时」升级为独立的「定时任务」页（升级后首次启动会自动把旧配置里已启用的每日定时导入为计划任务）。计划任务在软件运行时（含最小化到托盘）生效；同一时间只执行一个任务，错过的时间点不补跑。

---

## 一、功能一览

| 站点 | 功能 | 实现 |
| --- | --- | --- |
| **WorkBuddy 多账号签到** | Buddy 加油站每日签到、成长任务领奖、派猫猫旅行（`refresh / sign / travel / growth / all`） | 原版 01 号 JS 模板原样还原 |
| **派猫猫旅行签到** | 单账号旅行状态查询 / 领取奖励 / 再次派出 | 原版 03 号 JS 模板原样还原 |
| **豆包多账号签到** | 「免费领额度」每日签到（`pc_incentive_task_mvp_v3/v2/v1`） | 原版 04 号 JS 模板原样还原 |
| **Trae CN 多账号签到** | 网页登录态换 Cloud-IDE-JWT → `checkin_credits/status` → `claim` | 登录用原版 05 号模板；签到积分接口为重建模板 |
| **百度贴吧签到** | 读取关注贴吧列表，只签未签到的贴吧；支持网页登录抓 BDUSS 或手动输入 BDUSS | 按原版端点用 `requests` 实现 |
| **吾爱破解签到** | 「每日签到红包」任务申请 + 核对完成日期 | 重建 JS 模板（Discuz 任务页流程） |
| **2345 每日签到** | 读取签到状态、点击签到、连续签到天数 | 重建 JS 模板（页面 DOM 流程，尽力还原） |
| **V2free 每日签到** | w1.soxo.top（SSPanel）每日签到领取流量：读取上次签到/主套餐剩余流量，`POST /user/checkin`；自动勾选隐藏的「记住我」保持登录态，503/人机验证自动重试 | 重建 JS 模板（`soxo.js`） |

外加原版完整宿主功能：

- 侧边导航（`QSS` 原样，主色 `#2563EB`、Fusion 风格、Microsoft YaHei）
- 多账号表格、添加账号 / 重新登录 / 移除账号
- 内嵌浏览器登录（每账号独立 Profile，登录态持久化）
- Cookie 快照 `cookies.dat` 使用 **Windows DPAPI** 加密
- 定时任务：每天 / 每周 / 每月计划任务（可启停、编辑、立即运行；到点自动执行；支持「全部站点一键签到」）
- 开机自动签到（后台托盘运行，启动后自动执行 `all / sign`）
- 失败 **每 30 分钟自动重试**（`429/502/503/504/timeout/network` 等），登录失效标记并托盘提醒
- 托盘常驻、关闭到托盘、启动最小化到托盘、登录 Windows 后自动启动
- 全局「一键签到已登录账号」（逐站点串行执行，并记入运行日志）
- 运行日志：记录每次计划 / 手动 / 开机执行结果，可查看各站点明细、搜索筛选、重新运行、清空
- 首页：站点概览、任务和运行日志入口
- 设置页：常规开关自动保存、请求超时 5～60 秒、数据目录迁移、配置备份 / 恢复、恢复默认
- 单实例互斥锁（`CheckinAssistant.lock`）、`webview-debug.log` 调试日志
- **版本检测与在线更新**：启动自动检查 GitHub Release；点击侧栏顶部版本号手动检查；发现新版本可一键下载、静默覆盖安装并自动重启

---

## 二、源码运行（开发 / 二次开发）

> 只想直接使用请下载上面的安装包；以下是源码运行方式。

### 方式 A：一键脚本（推荐）

1. 安装 **Python 3.10+（64 位）**，安装时勾选 `Add Python to PATH`
2. 双击 `install.bat`（创建 `.venv` 并安装依赖；已默认使用清华 PyPI 镜像，国内下载更快）
3. 双击 `run.bat` 启动

> 依赖约 270 MB（PySide6 6.12 起把 QtWebEngine 拆成独立 wheel）。直连 PyPI 很慢时请务必使用镜像：
> `.venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt`

### 方式 B：命令行

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
.venv\Scripts\python.exe main.py
```

> 依赖：`PySide6>=6.6`（含 QtWebEngine）、`requests>=2.31`。首次运行 WebView 引擎需要数秒初始化。
> 程序为便携模式：账号、配置、浏览器 Profile 全部写在项目目录的 `data/` 下（可在「设置 → 数据保存位置」迁移到其它磁盘）。
> 启动参数与原版一致：`--disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows --no-sandbox`；
> 若系统通过 `HTTP_PROXY/HTTPS_PROXY` 环境变量配置了代理，程序会自动把代理传给内置 Chromium。

### 使用流程

1. 左侧选站点 → 点「添加账号 / 登录账号」→ 在内嵌浏览器中扫码 / 验证码 / 密码登录 → 登录成功自动保存并关闭窗口
2. 点「刷新 / 查询」看状态 → 点「一键签到 / 自动任务 / 派猫猫旅行 / 领成长奖励」执行
3. 「定时任务」页规划每天 / 每周 / 每月的自动签到并启停或立即运行；「运行日志」页查看每次执行结果与失败详情；点击侧栏顶部版本号检查更新
4. 「设置」里可开启：开机自动签到、失败自动重试、托盘提醒、默认打开页面、超时时间
5. 关闭窗口默认最小化到托盘，右键托盘图标可退出

---

## 三、目录结构

```
auto-checkin-assistant-v1.2/
├─ main.py                        入口（设置 QtWebEngine Chromium flags）
├─ install.bat / run.bat                源码运行脚本
├─ build.bat / build_installer.bat      PyInstaller 打包 / 生成 Inno 安装包
├─ installer.iss                        Inno Setup 安装包脚本
├─ assets/app.ico                       程序图标
├─ scripts/trim_dist.py                 裁剪打包产物中未使用的资源
├─ requirements.txt
├─ checkin_assistant/
│  ├─ app.py                      单实例锁、主题、主窗口启动
│  ├─ main_window.py              MainWindow：侧边导航、页面栈、托盘、一键签到
│  ├─ scheduler.py                计划任务调度（到点触发 / 串行执行）+ 失败重试巡检 + 运行记录
│  ├─ tasks.py                    计划任务模型：每天 / 每周 / 每月规则、描述、下次执行时间、tasks.json 存储
│  ├─ history.py                  运行日志存储 run_history.json、时间/耗时格式化
│  ├─ home_page.py                首页：站点与任务概览
│  ├─ tasks_page.py               定时任务页：计划任务列表、新建/编辑弹窗、启停开关、立即运行
│  ├─ runlogs_page.py             运行日志页：记录列表、筛选搜索、详情弹窗、运行错误处理
│  ├─ theme.py                    Fusion + theme.qss + 字体 + 程序图标
│  ├─ store.py                    Settings / AccountStore / CookieVault / DPAPI
│  ├─ runtime.py                  运行期全局上下文
│  ├─ sites.py                    7 个站点配置（URL 来自原程序字符串表）
│  ├─ web.py                      QtWebEngine 封装：Profile、Cookie 采集、登录窗口、后台 JS 任务队列
│  ├─ widgets.py                  卡片 / 按钮 / 小节标题等组件
│  ├─ pages.py                    SettingsTab（设置页）、GuidePage（使用说明）
│  ├─ updater.py                  版本检测 / 下载安装包 / 静默覆盖安装并重启
│  ├─ version_popover.py          侧栏版本号浮层
│  ├─ autostart.py                HKCU Run 开机自启
│  ├─ js_templates.py             JS 模板读取与 __MODE__ 等占位符替换
│  ├─ plugins/
│  │  ├─ base.py                  SitePage 基类
│  │  ├─ multi.py                 MultiAccountPage：多账号表格 + 批量执行 + 重试
│  │  ├─ workbuddy.py             WorkBuddyAccountsTab
│  │  ├─ travel.py                WorkBuddyTravelPlugin
│  │  ├─ doubao.py                豆包 MultiAccountTab
│  │  ├─ traecn.py                Trae CN MultiAccountTab
│  │  ├─ tieba_api.py / tieba.py  百度贴吧（HTTP 核心 + 页面）
│  │  ├─ pojie52.py               吾爱破解
│  │  ├─ nav2345.py               2345 每日签到
│  │  └─ single.py                SinglePageBase（CheckinTab 复刻）
│  └─ resources/
│     ├─ theme.qss                原版 QSS 原样提取（8.6 KB）
│     ├─ js/                      原版 5 段模板 + 3 段重建模板
│     └─ icons/ arrow-up / arrow-down / check
├─ tests/                         unittest：存储/DPAPI、贴吧核心、JS 语法、任务调度、运行日志、更新器
└─ docs/
   ├─ 逆向还原说明.txt             逆向报告（类清单、配置键、API 端点）
   ├─ screenshot-main.png          主界面截图（首页）
   ├─ screenshot-home.png          旧版首页截图
   ├─ screenshot-tasks.png         定时任务页
   ├─ screenshot-runlogs.png       运行日志页
   ├─ screenshot-update.png        更新面板
   └─ screenshot-settings.png      设置页截图
```

---

## 四、与原版的一致性说明（重要）

**100% 原样还原的部分**

- `resources/js/workbuddy_all.js`（01 号模板，13.7 KB）：WorkBuddy 签到 + 成长任务 + 派猫猫旅行
- `resources/js/workbuddy_legacy.js`（02 号模板，含 `/*SEED*/`、`/*SIGN_CALL*/` 宿主占位符）
- `resources/js/workbuddy_travel.js`（03 号模板）：派猫猫旅行
- `resources/js/doubao.js`（04 号模板）：豆包每日签到
- `resources/js/traecn.js`（05 号模板）：Trae CN 网页登录态换令牌
- `resources/theme.qss`：原版界面样式表
- 界面文案、提示语、错误提示大量沿用原版中文字符串

**按原版行为重建的部分（无源码，仅能从字符串表 / 符号表 / 接口推断）**

- C++ 宿主：原版是已编译的 Qt 6 + WebView2 程序，无法拿到 `.cpp`。本项目按符号表还原的类结构（MainWindow / PluginManager / CheckinTab / SettingsTab / Scheduler / WebLoginDialog / WebTaskDialog 等）用 PySide6 等价实现。
- 浏览器内核：原版用 **WebView2**，本项目用 **QtWebEngine**（Chromium）。同款注入方式：页面上下文执行 JS → `window.__wvTask` 轮询取结果；同样设置 `--disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows`。
- **吾爱破解**（`pojie52.js`）：Discuz 任务页流程（`home.php?mod=task` → `do=apply` → `item=done` 核对「完成于」）按原版字符串重建。
- **2345 签到**（`nav2345.js`）：原版走 `api.yl234.com/pcnew/pc/public`，请求参数未知，本实现改用页面 DOM 读取 + 点击签到 + 复核；站点改版时可能需要调整。
- **Trae CN 签到积分**（`traecn_checkin.js`）：原版在 C++ 中调用 `api.trae.cn/trae/api/v2/ug/checkin_credits/status|claim`，请求头按字符串表推断（`token` / `x-cloudide-token` / `req_source` / `deviceId`），若站点要求设备校验可能提示失败。
- **百度贴吧**：按原版端点（`/dc/common/tbs`、`/mo/q/newmoindex`、`/sign/add`）用 `requests` 实现，支持网页登录抓 BDUSS 与手动输入 BDUSS。
- **V2free 每日签到**（`soxo.js`）：新站点（v1.3.0 新增），按 SSPanel 面板行为实现：内嵌浏览器登录后，`POST /user/checkin` 签到（返回 `ret/msg/traffic`），通过 `/user` 页面文案解析「上次签到 / 剩余流量 / 已签到」。
- **v1.3.1 修复**：V2free 页面里的 Google 翻译挂件、Cloudflare 统计、客服挂件（`css.v2ai.top`）在国内直连时会一直挂起，导致登录页空白并误报「页面加载中断」。现已在浏览器内核层拦截这些无关第三方域名（`web.py` 的 `ThirdPartyBlocker`），并增加「`loadFinished` 未按时到达时用 JS 探测 `document.readyState`」兜底、加载失败自动重试两次。
- **v1.4.2 修复（V2free）**：① 站点把登录页的「记住我」复选框用 `display:none` 藏了起来，不勾选时后台只发短效 Cookie（本面板 `expire_in` 仅 1 小时；旧版 SSPanel 为 1 天），所以隔天就要重新登录。现在登录弹窗加载完成后会用 JS 自动勾选 `#remember_me`（登录请求带 `remember_me=week`），后台按 `rememberMeDuration` 发放登录态（默认约 7 天），并在 `webview-debug.log` 记录 `remember_me auto-checked` 与 `expire_in=...（约 N 天后过期）` 便于核对。② 签到遇到 Cloudflare 人机验证 / 503（返回 HTML 页面而不是 JSON）时，`soxo.js` 识别后返回 `challenge=true`，插件等待 5 秒 / 12 秒重新打开 `/user` 后再试（最多 2 次）；普通 5xx 与「请求过于频繁」在页面内退避重试 3 次，不再直接报「签到接口返回异常（HTTP 503）」。③ 流量文案适配现行页面「主套餐剩余:[VIP2] 85.55GB」（兼容旧版「剩余流量 xx GB」）。

**已知差异**

- 原版还包含「旧版单账号会话导入 / 桌面端账号导入」与「WorkBuddy 单账号 Buddy 加油站（codebuddy.cn）」页面；本复刻以「多账号综合页」为主（同一套 01 号模板已覆盖签到 + 旅行 + 成长任务），未单独做旧版导入入口，但保留了 02 号旧版 Token 模板与替换函数。
- 原版 C++ 插件里的「安全验证弹出窗口（滑块 / 验证码）」逻辑未复刻；吾爱破解若触发验证会直接提示失败。
- 账号表格的拖拽排序未实现（原版支持上下拖动调整顺序）。

---

## 五、数据与安全

程序运行后在 `data/` 生成：

```
data/
├─ config.ini                 主配置（常规开关、每站点定时、上次打开页面）
├─ accounts.json              账号列表与签到状态（不含 Cookie）
├─ cookies.dat                Cookie 快照，Windows DPAPI 加密（当前用户绑定）
├─ CheckinAssistant.lock      单实例互斥锁
├─ logs/webview-debug.log     浏览器任务调试日志
└─ profiles/<site>/<账号ID>/  每个账号独立的 Chromium Profile（登录态持久化）
```

- 登录凭据仅保存在本机；`cookies.dat` 与账号 Profile 不要提交到 Git（`.gitignore` 已排除 `data/`）。
- 删除账号 / 退出账号会清理对应 Profile 目录与 Cookie 快照。
- 数据目录可在「设置 → 更改目录」递归迁移；程序根目录的 `CheckinAssistant.ini` 记录 `dataDir` 指针。

---

## 六、测试

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- `tests/test_store.py`：DPAPI 加解密、Settings 持久化、AccountStore、数据目录迁移、CookieVault
- `tests/test_tieba_api.py`：贴吧 query / sign / 校验（mock requests，不触网）
- `tests/test_js_templates.py`：模板完整性、占位符替换、`node --check` 语法检查（无 node 时自动跳过）
- `tests/test_updater.py`：版本号比较、Release JSON 解析、更新批处理脚本内容、模拟更新源请求
- `tests/test_web_block.py`：第三方挂件域名拦截白名单/黑名单
- `tests/test_tasks.py`：每天/每周/每月调度规则、描述与下次执行时间、TaskStore 增删改与迁移
- `tests/test_history.py`：运行日志存储、时间/耗时格式化、条数上限
- `tests/test_scheduler.py`：调度器执行流程（假页面：单站点 / 全部站点 / 部分失败 / 忙碌拒绝 / 到点只触发一次）

---

## 七、打包为 exe / 安装包

- `build.bat`：PyInstaller `--onedir --windowed` 打包 + `scripts/trim_dist.py` 裁剪未使用资源（调试版 WebEngine 资源、多余语言包等，约省 150 MB），产物在 `dist\CheckinAssistant\CheckinAssistant.exe`
- `build_installer.bat`：在 `build.bat` 基础上调用 Inno Setup 7 的 `ISCC.exe` 编译 `installer.iss`，生成单文件安装包 `release\CheckinAssistant-V1.4.1-Windows-x64-Setup.exe`（默认装到 D 盘、可选桌面快捷方式、带卸载程序）。本机 Inno Setup 可放 `D://toolcache//InnoSetup` 或设置环境变量 `ISCC`
- 发布包自检：`CheckinAssistant.exe --selftest-web` 会在后台加载 workbuddy.cn 执行原版 JS 模板，结果写入 `data\selftest.log`，用于验证打包后的 QtWebEngine 资源完整
- 更新链路自检：`CheckinAssistant.exe --selftest-update --apply` 会查询更新源（可用环境变量 `CHECKIN_UPDATE_FEED` 指向本地模拟源）、下载安装包并拉起静默覆盖安装，结果写入 `data\selftest_update.log`

---

## 八、免责声明与许可

- 本项目仅用于**学习逆向与桌面自动化技术**，以及**本人账号**的每日签到；请勿用于批量注册、代签、商业牟利或任何违反站点服务条款的行为。
- 各站点接口可能随时变更，因站点改版或风控导致的签到失败与账号风险由使用者自行承担。
- 原程序版权归其原作者所有；本仓库不含原程序二进制，仅包含逆向得出的脚本模板、样式与重写代码。
- 本项目代码以 **MIT License** 发布，详见 `LICENSE`。
