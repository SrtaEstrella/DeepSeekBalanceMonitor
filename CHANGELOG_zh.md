# 更新日志

所有值得记录的变更均记录于此。

## Python v2.5.1 (2026-12-29)

同步上游 Python `v2.4.2` 及 Rust 2.x 自 `v2.4.2` 至 `v2.5.1` 的全部 Python 侧改进（`rust-windows/`、`rust-linux/` 与 Rainmeter 已移除或保持停维；沿用 `v2.4.2`「订阅并入概览」设定）。

### 新增

- **新平台家族（共 10 家族 23 可选条目）**：
  - **Xiaomi MiMo**：按量余额（`mimo`，`sk-` Key，`total_available - frozen_balance`）与 Token Plan（`mimo_token_plan`，`tp-` Key，解析 `quota` 积分池与 UTC `period.end_at`）。
  - **Kimi For Coding**：`kimi_coding_cn` / `kimi_coding_global`（旧计数窗口优先，`usages.*_ratio` 补齐 `monthly` 与 `monthly_code`）。
  - **StepFun Step Plan**：`stepfun_plan_cn` / `stepfun_plan_global`（兼容 `coding` 与 `token` 双形态）。
  - **GLM 按量余额**：`glm_payg_cn` / `glm_payg_global`（优先取 `availableBalance`）。
  - `command_code_goat` 保留为隐藏兼容别名，老配置自动路由到新 4 步查询。
- **桌面小工具卡片拖动排序**：账户管理页新增「桌面小工具卡片顺序」面板，支持拖动左侧 6 点把手或点击上下箭头跨类型混排余额与订阅卡片，持久化至自有字段 `widget_order` 并实时同步到 18964 载荷。
- **按套餐周期统计图与手动到期日（`billing_day`）并入概览页**：沿用 `v2.4.2`「订阅并入概览」设定，在概览页双列卡片中（单数落单卡片固定占左半栏、顶部对齐）将套餐额度条、独立每月重置日（1–31，留空自动推算）与内嵌 `Canvas` 柱状图合一展示，支持「本周期 / 各周期」切换及前后翻页（控件操作不误触卡片跳转）。
- **主窗口图标化与配置引导**：新增 `src/ui/icons.py`（基于已有 `Pillow` 绘制小图标，消除缺字方框）；账户为空时展示 3 步快速配置引导卡，平台下拉与工具栏新增官方控制台直达外链；概览页增加汇总刷新栏。

### 修复与加固

- **合入上游 Python `v2.4.2`**：彻底移除 Rainmeter（`rainmeter-widget/`、17654 服务、打包脚本与 CI）；新增「自定义告警线」开关；首选账户月预算同样触发超预算通知；套餐账户隐藏月预算；API 表单按内容自适应尺寸、账单周期本地化展示与提示自动换行；默认主题「过快」托盘色加深；失败 tab builder 不再后台无限重试。
- **全平台客户端对齐 `cc-switch`**：DeepSeek 多币种过滤 0 余额空钱包；GLM Coding 按 `unit` 识别 `5h`/`weekly`、默认裸 Key 401 回退 `Bearer`；MiniMax 处理 `current_weekly_status == 3/2`、跳过媒体模型、Coding 首选 `api.` 域名、状态页未知不再假报正常；Command Code 升级 4 步 `/alpha` 查询移除硬编码价格表；OpenCode Go 公开回退切换至 `/inference/go/v1/usage` → `/zen/go/v1/usage` 并丢弃 0% 滚动占位倒计时；OpenRouter 403 回退 `/api/v1/key`；CodeArts 补充 `used`/`cap`。
- **HTTP 安全基座**：`src/platforms/_http.py` 新增 `clean_header_token`、1 MiB/4 MiB 响应体上限、`sanitize_message`（含 `tp-` 脱敏）、`json_f64`、`parse_reset_seconds` 及线程局部 `OpenerDirector`（消除多线程并发代理竞态）。
- **存储、配置与备份加固**：`save_config` 改为唯一临时文件 + `fsync` + `os.replace` 原子写（含重试）；日志超 2 MiB 自动轮转并脱敏/转义换行；备份先写临时目录再原子改名并拦截自恢复与损坏密钥文件；`package_history` 向后兼容新增 `monthly_code_percent`、`monthly_code_reset`、`primary_used`、`primary_cap` 并启用 `PRAGMA user_version=2`（保留负数桶归一化）；新增 120s 写入去重；`get_today_spend` 改读 `total` 并隔离币种；`get_package_daily_usage` 按 `primary_window` 自动回退；重复密钥改为表单内联红色报错拦截。
- **18964 小工具服务端加固**：版本号升至 `2.5.1`、`HEATMAP_DAYS = 36`、新增 `window_monthly_code`、按 `widget_order` 输出、顶层 `today_spend` 取首个有消耗账户、新增回环 `Host` 校验（403）、8 KiB 请求限制、`/check` 5s 冷却与按 revision 缓存序列化载荷。
- **概览页套餐卡细节**：统一隐藏未返回窗口；倒计时列按实测文本宽度显示，避免长倒计时左侧截字；美元池与积分池分别按 `$x.xx` 与千分位整数展示。

## Python v2.4.2 (2026-12-20)

### 变更

- **移除 Rainmeter 支持。** 17654 接口及其皮肤、构建脚本与 CI 一并删除，桌面小部件只保留 Rust 2.x 的 `dsmon2-widget`。
- **「订阅」并入「概览」。** 不再有单独的订阅页；套餐账户的额度窗口与今日消耗直接展开在概览卡片上。
- **账户告警线改为「自定义告警线」开关**（默认关闭）。开启后按该账户自己的告警线判断，关闭则不设账户线；不再用填 0 表示「使用全局告警线」。

### 修复

- **月预算**：首选账户的月预算也会触发超预算通知。
- 界面细节：API 编辑/新增窗口按内容自适应，修复高 DPI 下的右侧裁切与底部空白；套餐账户不再显示月预算字段；提示文案与换行整理，默认主题「过快」态颜色略加深。

## Python v2.4.1 (2026-12-11)

### 新增

- **华为云码道 CodeArts 积分额度。** 账户在「管理」页填写 AK 与 SK（用冒号分隔）；
  请求在本机用 `SDK-HMAC-SHA256` 签名后直接调用
  `/snap-manager/v1/statistics/plugin`，不依赖本地代理、环境变量或额外登录。订阅页显示
  总积分、基础积分包、按需积分包与赠送积分包；总积分参与套餐低额告警，小工具载荷同样带
  这四个窗口。

### 变更

- **OpenCode Go 额度改为精确读取。** 客户端优先请求 Console 的 Go 状态接口
  （`/console/api/go/status`）的 `usedMicroCents` 与 `limitMicroCents`，百分比会保留小数，
  不再被公开接口的整数抹掉；该内部接口不可用时回退 `/zen/go/v1/usage`。OpenCode Go 不再使用
  本地插值模型；Command Code GOAT 仍保留窗口池插值。

## Python v2.4.0 (2026-11-12)

Python 版对齐 Rust 2.4 的账户化可用性特性，同时保留自己的模型：`apis[]`、首选账户、
单打查询与 Rust 2.x 小工具的 18964 契约都保持原样。

### 新增

- **概览页**：按币种合计，每个账户一行，风险高的在前；点击一行会在「管理」页选中该账户。
- **订阅页**：每个套餐账户一张卡，显示各窗口、剩余比例与重置倒计时。
- **账户级告警线与预算**：每个账户可设自己的告警线（按量填金额，套餐填剩余百分比）、
  月预算与告警开关；首选账户设了自己的线时覆盖全局线。
- **安静时段**：时段内所有通知静默（23 → 7 支持跨午夜）；判定是跳过而不是消耗，
  时段结束后不会补发旧告警。
- **密钥测试与查重**：账户表单可在保存前测试密钥，并拒绝已被其他账户使用的密钥。
- **失败处理**：连续失败计数，达到 3 次提醒一次，之后按指数退避重试（上限 1 小时）；
  手动刷新会清除退避。
- **备份与恢复**：一键把配置、加密密钥库、密钥文件与历史数据库复制到
  `backups/<时间戳>/`；恢复在下次启动时应用，被替换的文件保留为 `.before-restore-*`。
- **小工具载荷 v3**：`platforms[]` 带 `account_id` 与 `account_name`，每个余额账户带自己的
  `today_spend`，`show_in_widget: false` 的账户不出现。Rust `dsmon2-widget` 可直接读取本版；
  旧的 Rainmeter 17654 接口已停止维护。

### 变更

- **版本号改为 2.4.0**，与 Rust 线对齐。
- **托盘提示列出所有余额账户**与所有套餐的剩余比例，不再只显示首选。
- **Rust 1.x（Windows/Linux）与 Rainmeter 不再维护。** Rust 版本请使用 Rust 2.x：
  <https://github.com/wenyinos/DeepSeekBalanceMonitor/releases/latest>。

### 说明

- 既有行为保持不变：`apis[]`/`api_id`、首选账户、并发/单打查询、全局阈值、单日消耗线。
  Rainmeter 17654 载荷已停止维护。

## Python v2.0.3 Dev (2026-10-02)

### 新增

- **GLM Coding Plan 与 OpenRouter 平台**：前者走半公开监控端点（401 时回退裸 Key），后者仅支持 Management Key；注册表扩至 15 平台
- **并行 / 单打双查询模式**（`config.fetch_mode`）：单打模式只查首选 API，且早返回前必须补上轮询调度，否则自动轮询停止
- **OCGo 余额插值模型**：把整数周/月剩余精化为连续小数（池比推进 + round 区间钳制），看板折线与坐标轴刻度随之精化；窗口标签改为「周余量 / 月余量」，插值结果按 1 位小数显示

### 修复

- **余额口径**：负的分量不再计入可用余额——`充值 -0.10 + 赠送 6.00` 现在读作 **6.00**，而非 API 原始相加的 5.90。`total` 由钳制后的分量重算，历史中已存的负分量行在打开数据库时幂等修正（只动 `topped<0 OR granted<0`，OpenRouter 那类「累计充值」列不受影响）
- **统计口径**：消耗速率与「预计可用」此前读 `topped`（充值）列，充值恒定时速率恒为 0、预计可用甚至算出负值（显示「预计可用忙时 -0.1 小时」）；现改读 `total`（赠送余额参与统计），预计可用基数按 0 钳制
- **DeepSeek 服务状态此前永远报「服务正常」**：原状态源 `status.flashcat.cloud/deepseek` 实际是 **FlashDuty 自家**状态页（302 到根页面，整页 0 处 deepseek），且组件名匹配与嵌套告警解析两处都与真实页面不符——该功能只可能输出「服务正常」或「状态未知」，异常状态在结构上无法出现。现改为双源（规范域名 `status.deepseek.com` 优先 + FlashDuty 后端主机 `cn.statuspage.flashduty.com/deepseek` 兜底）、页面身份校验（认不出即报「未知」，绝不假报正常）、RSC 分块解码 + 括号配对解析告警、只看 API 类组件，并补齐 `docs/INTERFACES.md` §7.4 的状态归一映射（`degraded_performance` → minor、`major_outage` → critical）
- **速率样本门槛**：参与加权的区间最短时长改由轮询周期推导（`max(60 秒, 半个周期)`），替代 0.01 小时（36 秒）的经验值——此前一个 46 秒区间携带 0.08 落差即可独占权重、外推出 6.26/小时
- **设置保存后自动轮询静默停止**：余额查询循环改在 `finally` 中重挂下一轮，设置保存改用 `restart_polling()` 原子取消并重启
- **OCGo 精化剩余改用 round 区间语义**（`|精化 − 原始| ≤ 0.5`，与 API 取整整数一致），替代原 floor 区间——floor 区间会把估计钉在原始整数之上（实测 864/1258 点偏差 > 0.5）
- **Command Code 月度额度改由窗口 cap 反推**（API 不再返回 `planId`），标准条目也能显示月度；`command_code_goat` 条目新增 `window_pools`（14/35/70）参与插值；加成额度不再产生负值
- **本地状态接口不再向浏览器开放**：Rainmeter HTTP 接口不再返回 `Access-Control-Allow-Origin: *`——此前浏览器里任意网页都能读取本机余额/订阅数据，并可调用 `/check` 触发查询（Rainmeter 的 WebParser 不依赖 CORS）
- **配置文件不可解析时先备份**：`config.json` 解析失败现在先复制为 `config.json.corrupt` 再回落默认值——此前只在日志留一行，此后任何保存都会覆盖原文件（2026-08-21 实际发生过一次）
- **导出路径展开变量**：`~` 与 `%VAR%` 会被真正展开；此前 `%USERPROFILE%\balance.csv` 会生成一个字面量目录名
- **额度百分比钳制到 0–100**：OCGo / GLM / MiniMax 的 `usage_percent` 与 `percent_remaining` 统一夹取（对齐 `docs/INTERFACES.md` §7.3）；Command Code 的「剩余可 >100%」为既定设计，保持不变
- **阻止重复启动**：新增单实例锁（Windows 命名互斥体，其它平台 flock），二次启动给出自关闭提示后退出——此前双实例会争抢 SQLite 与托盘图标文件
- **首次打开主界面不再卡顿（启动预热）**：首个文案带 emoji 的 `ttk.Button` 在 Windows 上需 0.6–0.9 s 初始化 emoji 字体回退（每进程一次），现已提前到启动阶段预热；同时预热一个 `-alpha 0` 的不可见窗口，把"进程内首个 Toplevel 首帧绘制"的一次性成本（实测 327 ms）也移出首开路径
- **看板首开不再重复与过量绘制**：画布的 `<Configure>` 会在几何管理器给出真实尺寸**之前**先触发一次，叠加构建末尾的那次重绘，首开实际画了 **9 次**（其中 **6 次画在 1×1 画布上**，白造一批随即被丢弃的图元）；现尺寸未就绪即跳过，只由拿到真实尺寸的那次绘制。另把余额折线"每个数据点一个圆点"（30 天序列 = **729 个画布图元**，占该区块 98%，而悬停命中判定读的是内存列表、不依赖它们）改为等比抽样（≤48 个），三个图表区块改为每个空闲 tick 建一个，主窗改为**先映射窗口再构建 tab**。实测：绘制总耗时 106 → 59 ms、折线图元 745 → 65、真实窗口首开 461 → 322 ms

### 变更

- **SQLite 启用 WAL 并建立索引**：`(api_id, timestamp)` 与 `timestamp` 两种查询形态各有索引，写锁争用降低（轮询线程、Rainmeter、历史窗口与 macOS 端共用同一文件）

## Rust v1.5.0 (2026-09-16)

### 变更

- Windows 设置窗口重做：原来的四个标签页（账号 / 常规 / 历史 / 订阅）改为左侧导航加右侧卡片页面。左侧四个按钮切换页面，当前页按钮加粗；每页用带边框的卡片分组（账号页：凭据、OpenCode Go、Command Code，卡片标题即各平台的密钥标签；常规页：左列查询与代理，右列通用与图标外观）。控件、读写的配置项与保存 / 取消行为完全不变；窗口尺寸由 520×720 调整为 760×680 以容纳导航列。

### 说明

- Linux 版本本次没有改动，版本号跟随共用的 `rust-v*` tag，使一个 release 里的两个包同号发布。

## Rust v1.4.3 (2026-09-12)

### 修复

- Rust 双端：API 不再返回 `credits.planId` 后，Command Code 月度用量会从 CLI、Plasma 小组件、Windows 设置窗口与 Rainmeter `cc_monthly_*` 字段中消失；现改为由 5h/周滚动窗口上限（cap）自动识别档位与月度额度——Go 10 / GOAT 70 / Pro 80 / Max 10× 150 / Max 20× 300 / Team Pro 40 credits
- Rust 双端：月度用量按 `档位额度 − credits.monthlyCredits` 计算并钳制在额度内，加成额度不再产生负数；窗口 cap 未收录的套餐（纯充值账号无滚动窗口）月度仍显示不可用

### 变更

- Command Code：不再解析 `credits.planId`，移除固定 GOAT 70 credits 常量；月度窗口不再要求账号被识别为 GOAT 套餐

## Rust v1.4.2 (2026-09-06)

### 修复

- Rust Linux：`status_rank` 把未识别的服务状态排成最高级，状态页中无法解析的组件会掩盖真实的 `critical` 故障——CLI/小组件显示「状态未知」而非「关键不可用」；未知状态改为最低级，与 rust-windows 一致
- Rust 双端：忙时消耗速率算法在判断空闲切片时硬编码 10 分钟查询间隔，现改用配置的 `interval_minutes`；较大间隔（如 60 分钟）下正常轮询间隔不再被误判为空闲切片（此前会低估速率）
- Rust Windows：余额历史与 Rust Linux 一致按 120 秒窗口去重；此前每次查询都无条件入库，即使余额无变化，1 分钟间隔下每币种每天最多膨胀约 1440 行
- Rust Windows：`config.json` 损坏时不再静默重置全部配置——先备份为 `config.json.corrupt` 并写入日志
- Rust Windows：设置窗口先校验全部字段再保存凭据；此前查询间隔/预警线校验失败时，新 DeepSeek Key 已提前写入加密存储
- Rust Windows：导出路径真正展开 `%USERPROFILE%` 前缀；此前占位符只是提示，实际按字面量使用，会生成名为 `%USERPROFILE%` 的目录
- Rust 双端：OpenCode Go 用量百分比钳制到 0–100（此前 Linux CLI 可能打印超过 100% 的值）
- Rust 双端：多币种并存时余额展示与低余额预警优先取 CNY，而非字典序第一个币种（此前可能拿 USD 数值与人民币预警线比较）

### 变更

- Rust 双端：SQLite 启用 WAL 日志模式与 5 秒 busy timeout，并为 `timestamp` 与（`currency`, `timestamp`）建索引；并发访问（Windows UI 线程与余额查询 / OpenCode Go / Command Code / Rainmeter 线程，Linux 守护进程与 widget-status 命令）不再因锁冲突报 "database is locked"，历史查询走索引
- Rust Windows：托盘字体改为进程内加载一次（线程局部缓存），不再每次刷新托盘都读字体文件；移除未使用的 `ensure_config_file`

### 安全

- Rust Windows：通过命名互斥体阻止重复启动——第二实例记录日志、弹出原生提示框后退出，不再出现两个托盘图标争抢同一图标文件与数据库
- Rust Windows：本地 Rainmeter HTTP 服务不再返回 `Access-Control-Allow-Origin: *`，浏览器中打开的任意网页无法再借 CORS 读取余额/订阅数据或触发查询（Rainmeter 的 WebParser 不依赖 CORS）

## Python v2.0.2 (2026-09-02)

### 新增

- **Command Code 平台**（`src/platforms/command_code.py`）：`whoami`（取 orgId，失败容忍）→ `billing/credits` 双接口，展示 5h / 周 / 月三档额度（月度窗口依据 API 返回的套餐标识 `credits.planId`）
- 注册表、托盘、Rainmeter 与设置页随之联动（平台条目、计费窗口默认值、额度展示）

### 变更

- `CONTRIBUTING.md` 按 v2.0.2 的 Python-Windows 架构整体重写，版本号记为 2.0.2

## Rust v1.4.1 (2026-09-01)

### 变更

- Linux 安装按职责拆分：`dsmon` 二进制与 systemd 用户服务保持系统级安装（`/usr/local/bin/dsmon`、`/etc/systemd/user/dsmon.service`，需 sudo）；Plasma 小组件及其图标安装到用户目录（`~/.local/share/`），后续更新小组件无需 sudo
- Plasma 小组件改用绝对路径 `/usr/local/bin/dsmon` 调用 dsmon，确保 Plasma `executable` 引擎无论会话 PATH 如何都能找到
- 安装完毕后对 sudo 用户自动执行 `systemctl --user enable --now dsmon.service`，守护进程设为登录自启动并立即启动
- 非 systemd 发行版（如 OpenRC）：安装脚本跳过 systemd 服务文件，改为写入桌面自启动项（`~/.config/autostart/deepseek-balance-monitor.desktop`），在桌面登录时启动守护进程
- 安装时检测早期纯用户级安装（1.4.1 预览版：`~/.local/bin/dsmon`、`~/.config/systemd/user/dsmon.service`）遗留的用户级文件，并询问是否清理

## Rust v1.4.0 (2026-09-01)

### 新增

- Command Code 额度显示（Rust Windows 与 Rust Linux）：调用 `api.commandcode.ai/alpha/billing/credits`（经 `alpha/whoami` 获取 `orgId`），报告 5 小时 / 每周 / 每月三档用量；GOAT 套餐按 70 credits 推算月度用量，其他套餐显示为不可用
- Windows：设置窗口新增「订阅」标签页，同时展示 OpenCode Go 与 Command Code 两组额度（各含三档进度条与刷新按钮）；DeepSeek、OpenCode Go、Command Code 三个 API Key 统一在「账户」标签页输入
- Linux：新增 `dsmon command-code`（查询额度）、`dsmon command-code set-key <api_key>`（保存 API Key）与 `dsmon command-code json`（JSON 输出）CLI 命令
- Linux：Plasma 6 小组件新增「订阅」设置页展示 OpenCode Go 与 Command Code 额度，凭据集中在「账户」页；主视图新增 Command Code 区（三档用量进度条）
- Command Code API Key 加密存储于 `secure_settings` 表（独立 key：`command_code_api_key`），绝不写入 config.json
- Rust Windows：本地 Rainmeter `/widget-status` 接口新增 Command Code 额度字段（`cc_configured`、`cc_error`、`cc_5h|weekly|monthly_percent` 与 `_line`），后台线程每 10 分钟刷新缓存、查询失败保留上次成功数据——为后续 Rainmeter 皮肤接入预留接口；约定见 `rainmeter-widget/PYTHON_RAINMETER_INTEGRATION.md`

## Rust v1.3.3 (2026-08-30)

### 变更

- Rust Windows 从 native-tls（Schannel）迁移到 rustls + 内嵌 webpki-roots，与 rust-linux 统一：不再依赖系统证书库，Windows 7/8.1 开箱即用并获得 TLS 1.3；企业代理 / 安全软件做 HTTPS 检查时将无法通过证书校验（仅信任内嵌根证书）
- 移除 `scripts/update_windows_root_certs.bat`：内嵌根证书后不再需要（Python 版本本就仅支持 Windows 10+）；README 的 TLS 章节与目录树已同步更新

### 修复

- 设置窗口分组标题字体渲染错误：加粗标题不再硬编码 Segoe UI（其缺少 CJK 字形，中文 UI 下走字体回退或显示豆腐块），改用统一 UI 字体族并经真实字体枚举回落（Microsoft YaHei UI → Microsoft YaHei / SimSun）；同时去掉误传的 9 像素字号，标题不再小于正文

## Python v2.0.1 (2026-08-25)

### 新增

- **Kimi（CN / Global）与 StepFun（CN / Global）按量平台**：映射到应用三字段余额模型（充值 / 赠送 / 可用），货币随平台区域标注 CNY / USD

### 变更

- **包结构重构**：`src/` 拆分为 `core/`（基础设施）、`platforms/`（注册表与各平台 API 客户端）、`ui/`（全部 tkinter 界面）、`integrations/`（Rainmeter 接口）；新增共享 HTTP 层 `platforms/_http.py`；`api_client.py` 与 `settings_dialog.py` 拆解并入新结构；`credential_store.py` 由 `core/secure_settings.py` 取代
- 循环依赖消解：`core/paths.py` 作为叶子打破 config ↔ secure_settings/storage 的环；`tray_app` ↔ `ui.main_window` 改为双向惰性导入保留
- 审计修复（凭据读写、代理安装、日志叶子化）

## Python v2.0.0 (2026-08-21)

### 新增

- **多平台多账号**：配置改为 `apis[]` 列表 + 首选 API，凭据按 API 分别加密存储，取代单 Key 单账号模型
- **统一主窗**（`ui/main_window.py`）：懒构建 tabs，内容首次选中才创建并链式预构建；Tab 顺序为 看板 / 管理 / 设置 /（开发者 demo）
- **管理页**（`ui/manage_frame.py`）：合并 API 管理与流水表，含「⭐ 设为首选」按钮，切换走托盘完整链路（图标 / 缓存 / 主窗同步）
- **看板**（`ui/history_dialog.py`）：余额变动折线、每日消耗热力图 / 柱状、时段分布三图表块，含悬浮提示与 API 选择器
- **MiniMax 套餐额度**支持

### 变更

- 架构解耦：打破循环依赖、提升惰性导入、i18n 收拢到 `core/config.py` 的 `_T` 字典、代码卫生清理
- macOS 侧 keystore / settings 精简为复用同一套 core 模块

## Rust v1.3.2 (2026-08-14)

### 变更

- Plasma 6 小组件设置页仿照 rust-windows 重新设计：新增「账户」页集中管理 DeepSeek 与 OpenCode Go 两个 API Key 及 OpenCode 额度进度条；「常规」页按「查询 / 通用 / 代理 / 图标外观」分组；独立的「OpenCode Go」设置页并入「账户」页
- Plasma 小组件主视图重新设计：DeepSeek 区采用四行布局（余额、上次查询、API 服务状态、预计可用），刷新按钮移至右上角并同时刷新 DeepSeek 与 OpenCode；OpenCode 区展示三档用量进度条，字号与进度条高度增大
- 两个区块统一字号层级与间距，视觉层次更清晰
- Rust Windows：本地 Rainmeter `/widget-status` 接口新增 OpenCode Go 额度字段（`og_configured`、`og_error`、`og_rolling|weekly|monthly_percent` 与 `_line`），后台线程每 10 分钟刷新缓存、查询失败保留上次成功数据；接口约定与 Python 版实施建议见 `rainmeter-widget/PYTHON_RAINMETER_INTEGRATION.md`

## Rust v1.3.1 (2026-08-14)

### 变更

- Windows 设置窗口重新设计：新增「账户」标签页集中管理 DeepSeek 与 OpenCode Go 两个 API Key；「设置」标签页按「查询 / 通用 / 代理 / 图标外观」分组，组标题加粗并带分隔线；所有控件对齐统一网格，标签与输入框列宽一致

## Rust v1.3.0 (2026-08-14)

### 变更

- OpenCode Go 额度改用官方 API（`opencode.ai/zen/go/v1/usage`，Bearer API Key 认证），取代原工作区仪表板爬虫方式（workspace ID + auth cookie）
- 凭据简化为单个 API Key，加密存储于 `secure_settings` 表（`opencode_go_api_key`），绝不写入 config.json
- Windows：设置窗口「OpenCode Go」标签页改为填写 API Key（替代原工作区 ID / Auth Cookie）
- Linux：`dsmon opencode-go set-key <api_key>` 保存 API Key；无参数时从 stdin 读取，与 `dsmon set-key` 行为一致
- Plasma：小组件「OpenCode Go」设置页新增 API Key 输入与保存（与 DeepSeek Key 相同模式）；额度进度条改用 `QtControls.ProgressBar` 保证可靠渲染

## Rust v1.2.10 (2026-08-02)

### 新增

- OpenCode Go 额度显示（Rust Windows 与 Rust Linux）：调用官方 `opencode.ai/zen/go/v1/usage` API（Bearer API Key 认证），报告 5 小时滚动 / 每周 / 每月三档用量的已用与剩余百分比及重置时间
- Windows：设置窗口新增「OpenCode Go」标签页，可填写 API Key 并手动刷新
- Linux：新增 `dsmon opencode-go`（查询额度）、`dsmon opencode-go set-key <api_key>`（保存 API Key）与 `dsmon opencode-go json`（JSON 输出）CLI 命令
- Linux：Plasma 6 小组件新增独立的「OpenCode Go」设置页面展示额度，直接从 `dsmon opencode-go json` 读取
- OpenCode Go API Key 加密存储于 `secure_settings` 表（独立 key：`opencode_go_api_key`），绝不写入 config.json

## Rust v1.2.6 (2026-06-08)

### 变更

- 消耗速率算法升级为忙时切片算法（移植自 Python v1.2.7）：过滤长闲时段与平直段，以忙时小时速率替代日均消耗
- 统一全平台显示格式：
  - 中文：`📊 忙时消耗 0.06/小时 | 预计可用 28 天 4 小时`
  - 英文：`📊 Busy: 0.06/hr | Est. 28d 4h remaining`
- 更新 `ConsumptionRate` 结构体：`daily_rate` → `hourly_rate`，`hours_left` → `busy_hours_left`
- 更新演示模式适配新字段
- Plasma 小组件更新为显示忙时小时消耗速率

### 平台特定

- **Rust Windows**：为 Rainmeter 小组件接口添加 `estimated_line` 字段
- **Rust Linux**：移除 `estimated_line`（Plasma 小组件不需要，直接使用 `consumption_rate` 字段）

## Python v1.2.7 (2026-05-28)

### 修复

- 修复 tkinter+pystray 双事件循环死锁导致打开设置/历史窗口时托盘图标卡死

### 变更

- 消耗速率改用忙时切片算法：过滤长闲时段与平直段，以忙时小时速率替代日均消耗显示

## Python v1.2.6 (2026-05-13)

### 修复

- 修复系统代理（Clash 等）关闭后连接拒绝且无法退出软件的问题：空 `ProxyHandler` 拦截系统代理，`socket.setdefaulttimeout` 全局兜底
- 修复无网络时 DNS 解析超时阻塞：全局 socket 超时 + 退出标志位检查
- 修复退出流程中 `cancel_timer` 潜在阻塞导致 `icon.stop()` 无法执行的问题：`icon.stop()` 提前至清理逻辑之前
- 移除 API Key 输入 `demo` 触发开发模式：Python 版仅用 `--demo` 命令

## Python v1.2.5 (2026-05-13)

### 新增

- 开发者 Demo 模式更新：启动时在线生成模拟历史数据；开发者面板新增自定义消耗速率数值显示
- 图标自定义颜色支持实时预览与色值保存时校验
- 历史记录支持按天查询，以 `YYYYMMDD` 格式筛选

### 变更

- 历史记录页解耦为独立模块 `src/history_dialog.py`
- 托盘通知和历史页的速率/时间/前缀等双语字段全面抽取为 i18n key

### 修复

- 修复设置页"启用代理"关闭时 `install_proxy("")` 误用空 `ProxyHandler` 覆盖系统代理的问题

## Rust v1.2.5 (2026-05-12)

### 新增

- 独立 Plasma 小组件发布资产：`deepseek-balance-monitor-*-plasmoid.plasmoid`
- Linux 发布 tar 包现在也在 `plasmoid/` 目录内包含同一套 Plasma 小组件
- Linux 发布资产新增 `checksums.txt`，用于校验 tar 包完整性

### 变更

- Plasma 小组件显示同步 Rainmeter 布局：余额行、相对上次查询时间、API 服务状态和预计剩余时间
- Plasma 小组件语言设置现在会把 `cfg_language` 同步回 `ui_language`，中英文选择在重启 Plasma 后仍保持
- 低余额显示颜色优先于 API 服务异常颜色，与 Rainmeter 点缀色规则保持一致
- Rust Linux 和 Rust Windows 的服务状态查询改用 FlashDuty 后台的 DeepSeek 状态页
- 消耗估算改用 7 天 topped 余额历史，数据不足时 fallback 到保留期窗口
- 代理设置新增显式启用开关，关闭代理时保留代理地址不清除

### 修复

- 修复 Linux Plasma 修改语言后重启 `plasmashell` 又恢复中文的问题
- 修复 Rust 移植版仍调用已移除 DeepSeek 状态 REST API 的问题
- 修复 Windows 设置页标题和底部状态行，使其符合 v1.2 设置页设计


## Python v1.2.2 (2026-05-12)

### 修复

- API 服务状态监测紧急迁移至 FlashDuty 端点，因 DeepSeek 官方已更换状态页底层

## Python v1.2.1 (2026-05-12)

### 新增

- Rainmeter 本地 HTTP 状态接口，启动时自动监听 `127.0.0.1:17654`，可独立开关
- Rainmeter `.rmskin` 皮肤打包脚本，CI 随 Release 自动构建
- Rainmeter 高分屏 2x 缩放版皮肤（中英双版）

### 变更

- API Key 加密存储统一为 Fernet + SQLite，保留原方案兼容性回退；save_config() 自动清空明文字段
- 代理改为开关 + 地址输入框，关闭时保留地址不清除
- 设置页标题简化为 `⚙️ 设置`，移除 footer 中的上次查询和余额行，底部显示版本号与贡献者信息
- 消耗速率恢复为 topped 余额 + 7 天窗口 + 加权平均，支持保留天数 fallback

## Rust v1.2 (2026-05-11)

### 新增

- Rust Windows 与 Rust Linux 版本号统一为 `1.2.0`
- SQLite `secure_settings` 加密存储 API Key（Rust Windows / Linux）
- 旧 `config.json.api_key` 明文自动迁移至加密存储
- Rust demo 模式：API Key 填入 `demo` 触发，数据写入独立 `demo_mode_balance` 表
- Rust Linux `dsmon set-key` 命令，加密更新 API Key
- Rust Linux `dsmon set <field> <value>` 命令，单字段配置更新
- Rust Linux 安装器首次检测到无 Key 或 Key 无效时提示输入
- Rust Linux `uninstall.sh` 卸载脚本（保留 Plasma 小组件）
- Plasma 6 小组件液态玻璃风格视图，支持余额、上次查询、服务状态、可用天数、刷新控制、emoji 状态文字
- Rainmeter 桌面小组件，通过本地 `127.0.0.1:17654` 接口获取数据；Rust Windows 现已提供该接口
- GitHub Actions 通过 `rmskin-builder` 自动打包 `.rmskin`

### 变更

- Rust Linux daemon 每次轮询重新读取配置，CLI 修改即时生效
- Rust Linux CLI 固定英文输出，不弹桌面通知
- Rust Windows 首次无 Key 时弹出设置对话框
- Rust Windows/Linux 分离 `ui_language`（GUI）与 `language`（CLI 固定英文）
- Rust CSV 导出默认保存到用户主目录，文件名带日期后缀
- Rust demo 余额不污染真实 `balance_history` 表
- Plasma 小组件设置改用 `dsmon set` 命令

## Python v1.2 (2026-05-11)

### 新增

- 自定义图标配色：5 套预置主题（默认/高对比/明亮/暗色模式/纯灰度）+ 自定义 hex 颜色 + 图标描边开关
- 历史记录页：分页表格 + 折线图 + 消耗速率分析，支持 CSV 导出
- 消耗速率估算：基于 topped 余额的非递增区间加权平均，在余额通知和历史页同步显示
- Demo 模式：`--demo` 启动，右键开发者面板调节各种参数
- HTTP 代理支持
- API Key 加密存储于 Windows 凭据管理器，config.json 降级为迁移入口
- MacOS WebView 设置界面
- 核心 API 解析和状态迁移的单元测试覆盖

### 变更

- 余额通知卡片：emoji 前缀 + 仅显示相对时间 + 服务状态调整到时间之前
- API 服务状态同步写入本地数据库
- 设置、历史、开发者面板共享 Tk 根窗口，避免窗口冲突；历史和开发者面板支持重复唤起聚焦
- 设置页底部显示版本号/贡献者/项目链接
- MacOS 构建脚本增加 DMG 打包

## Rust v1.1 (2026-05-10)

### 新增

- Rust Windows 原生托盘程序，支持 Win7+
- Rust Linux CLI + KDE Plasma 6 小组件
- Rust 历史功能：图表、天数/币种筛选、CSV 导出、`dsmon history` CLI
- Plasma 小组件守护进程启停 + 命令错误通知
- Windows 7/8.1 根证书更新辅助脚本

### 修复

- 修复 Plasma 小组件配置页
- Rust Windows 构建补充应用图标

## Python v1.1 (2026-05-10)

### 新增

- API 服务状态轮询（`status.deepseek.com`），托盘图标 API 异常时显示暖灰色，状态变化独立通知
- 托盘菜单「充值」直达 `platform.deepseek.com/top_up`
- SQLite 余额历史存储，日志与记录自动清理，可配置保留天数（默认 30 天）
- 社区移植 Python MacOS 应用程序，Keychain 加密
- 新增 CONTRIBUTING.md 供社区移植者参考
- GitHub Actions 自动构建，打包 Python EXE 并挂到 Release

### 变更

- 低余额提醒三选一：不提醒 / 持续提醒 / 仅提醒一次，默认仅一次
- 余额通知卡片重构：固定标题 + 内嵌明细 + 服务状态常驻
- 设置保存时校验字段数值范围或非法输入，并弹出警告
- 移除 `requests`，改用 stdlib `urllib.request`

## Rust v1.0.1 (2026-05-09)

内部开发版本号为 Windows v0.1.0/v0.1.1 及 Linux v0.2.0

### 新增

- 初始 Rust Windows 原生构建
- GitHub Actions Rust Windows 构建产物发布流程
- 编写 Rust Windows 构建文档
- 将 Rust Windows 移植合并入上游 Python 主分支
- 初始 Rust Linux `dsmon` 发布构建
- Linux 打包基础，支持命令行余额查询

### 修复

- Rust Windows 启动构建流程加固
- Rust workflow tag 触发器调整为 `rust-v*`，避免与 Python 版冲突
- 更新 Rust 移植同步文档

## Python v1.0.1 (2026-05-09)

### 变更

- 仓库结构重组为 `src/` 和 `scripts/`
- 废弃货币选择逻辑，因每个账号对应固定单一币种
- 设置对话框行为改进
- API Key 字符编码加固
- 图标配色和提醒开关优化
- README 文档更新：推荐直接下载为首选安装方式，优化预览图
- 代码审计、格式清理

## Python v1.0.0 (2026-05-06)

### 新增

- 首次公开发布 Python Windows 托盘应用
- 定时 DeepSeek 余额查询
- 低余额提醒
- 设置对话框（API Key、查询间隔、阈值、语言、开机自启）
- 托盘图标渲染
- Windows 可执行文件打包脚本
