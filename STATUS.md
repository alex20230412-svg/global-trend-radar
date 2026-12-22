# STATUS

## 2026-12-12 · 多家媒体漏报修复（Owner 已批准合并，生产验证待完成）

- 12/9–12/12 早报存档分组均 ok，早报已展示事件最多2家；12/9–12/11 六次白天提醒均 ok、未达到4家，确有3家未推送候选。4家独立媒体中 FMT 在12/12旧快照200条里占106条。
- 统一3家门槛，先按独立媒体保留最新40条、再公平分配总量200；保持同日去重及现有调度。增加高产源挤占、合并中英文源与3家提醒回归。
- Dot PR #69 的255项 CI 通过；#69 已合并 main（8c52411）。新增媒体候选 The Star、Astro AWANI 官方 RSS 已找到，robots 和实际 feed 尚未核实，不启用。
- 原 PR #70 CI 253 项通过；与 #69 合并后的完整候选需重新通过 CI。未发真实消息或重发历史。

## 2026-12-10 · 日报热搜词防错配（12/12 已合并）

- Google Trends 的搜索词与搜索量属于同一条记录，不能让一条无关关联报道改写榜单主题。本次修订为日报增加保守的标题匹配：无可信同词线索时保留原搜索词及 Trends 链接，不输出关联报道、AI 原因或由该条推导的生意线索；对得上的标题仍可显示背景及原搜索词。
- 12/12 Owner 批准，已合并 main；正常派发实测待完成。未修改采集、调度、周报、私库或 Telegram，也没有重发。跨语言标题或单字词可能保守降级到原搜索词，不视为采集失败。

最后更新 2026-12-22 09:20 MYT，Claude。

## 🈶 热搜一律中文（2026-12-22，#71，D-021）

- 问题：#69 后对不上新闻的搜索词连中文标签一起清掉，12/15 起马来西亚和全球热点每天只有 2–3 条中文；12/19、12/20 整份退回无 AI。
- 修正后预览 [50941548065](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/50941548065)（09:07）：`brief.mode=ai`、`brief-v5.6`，热搜、全球、App 全部中文，例如「银行遭网络攻击（搜索词：cyber attack banks）」、「马刺对公鹿」，App 用途「网购拼团」「直播带货」；`report delivery=SENT`、`china … SENT`、`youtube … SENT`。
- 防错配保留：对不上的新闻仍不交给 AI、不显示、不链接；这类词只显示中文意思，不写原因。

## 📰 多家媒体同时报道与白天提醒 · 已上线（2026-12-03，D-019）

- 起因：SPM 泄题新闻 12/2 晚起五家媒体都有，但 12/3 早报没有：热搜只看 Google 趋势，新闻栏每家取最早一条。
- #62：快照多一份 24 小时马来西亚标题池；Gemini 只负责分组，家数由程序按原始记录计算（当今大马中英文算一家）。≥3 家的事件放进「🔥 马来西亚热搜」，显示「N家 … 📰」；新闻栏先按家数排序，再放每家最新一条。新动作 `news-alert`：≥4 家、当天还没推过才发。
- #63：家数改按 24 小时内所有采集到的标题计算（马新社 RSS 只列 10 条，早上的新闻中午就被挤出）。
- 实测：`news-alert` [47053641731](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/47053641731)（14:xx）只数到 3 家，没发；#63 合并后 [47054519585](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/47054519585)（15:01）`news_status=ok`，「SPM试卷泄题事件（4 家在报：马新社、FMT、马来邮报、当今大马）」`report delivery=SENT`。同次还找到 3 家的「水灾区暂停停车传票」等，未达提醒门槛。
- Claude 定时任务 `trig_017pgb4CBsjBmi2GBe6yrg7h`「Global Trend Radar 白天新闻提醒」：每天 12:40、18:40 MYT 先派发采集，再派发 `news-alert`；自动批准，不推送手机通知（提醒本身就是 Telegram 消息）。
- 明早 08:40 起早报带 📰 行；早报展示过的事件会记在存档 `news_stories`，当天提醒不重复。
- 12/4 早报没有 📰：`brief.news_status=http_503`，主摘要成功，但新闻分组那次 Gemini 两个模型都回 503，30 秒后重试仍失败，按设计跳过。#67：分组遇到繁忙再等 45 秒试一次；标题池每家最多 40 条；report 时限 8 → 12 分钟；当天早报分组失败时，12:40 / 18:40 提醒门槛降到 3 家，补发早报漏掉的事件。12/3 18:40 提醒：分组正常，只有 3 家的事件（未达 4 家），没发。
- #65（Owner：「我不要这样的格式，看起来很乱。而且有些为什么没有翻译华语」）：提醒去掉编号行，每件事三行中文（事件和家数、说明、媒体），相关报道收进折叠区并附中文翻译；数字核对认得中文数字和英文、马来文小数字（「两名」= 2）；早报热议没有中文原因时不再显示外文标题。15:01 那条是旧格式，SPM 今天已推过，18:40 不会重发。

## 🪙 马来西亚日报金价 · 已上线（2026-12-02，D-018）

- 只在马来西亚日报，放在「新闻和天气」前：BNM Kijang Emas 1 oz 买卖中间价 ÷ 31.105 g，显示每克 RM 和 US$（BNM 17:00 美元中间价），附报价日期和来源。中国那条不放，也不比较。
- #59 加入读取（开关关闭）；main 上 live-check [46894050392](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/46894050392) 读到 `kijang=2026-12-02 buy=15178 sell=15819 rm_g=498.26 fx=fx_bnm usd_myr=4.1635 usd_g=119.67`；#60 打开开关。
- 预览 [46899225667](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/46899225667)（22:09 MYT）：`gold status=ok fx=ok`、`report delivery=SENT`、`china status=ok sent=SENT`、`youtube status=ok items=16 sent=SENT`。显示「每克 RM498.26 ≈ US$119.67」，中国那条没有金价。
- 21:57 的那次预览 [46897162335](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/46897162335) 几乎是空的（「数据来源 0/34」），原因是当天 12:27 之后没有采集，与金价无关；补跑采集 [46897383873](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/46897383873) 后才发 22:09 那份。中间一次预览在 checkout 卡住被取消，没有发出。
- 读不到 BNM 时显示「今天读不到 BNM 金价」，日报照常发出；报价超过 4 天不显示；汇率缺失只显示令吉。数字冻结在当天报告存档的 `gold` 字段。

## 独立中文周报 · 已合并（2026-12-02，PR #56、#58，D-018）

- 周日一次 `weekly` 先发「🇲🇾 马来西亚及全球流行周报」`weekly-YYYY-Www`，再静音发「🇨🇳 中国流行周报」`weekly-YYYY-Www-china`，各有台账，重跑不重发。D-016 每日任务不用改。
- 21:21 MYT 真实 `weekly-preview`（[46890445546](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/46890445546)）两条都送达。看到的三个问题已由 #58 修好：没有说明就不写「背景待核实」；App 表格只显示名字；生意线索不在半句截断。
- 第一份正式新周报：12/06（周日）09:05 MYT 后由每日任务派发。上一周只有 3 天记录，这次不会标 🆕。

## ⚠️ 采集几乎只靠每天 08:40

- 12/01 12:00 UTC 之后，GitHub 自己的每小时采集只触发过一次（12/02 04:27 UTC）。日报靠 D-016 任务在 08:40 先派发采集，所以照常；但白天或晚上临时发预览前，要先手动派发一次采集。

## ⚠️ GitHub 定时不可靠（2026-11-27 09:05 MYT）

- 第一份正式日报 `daily-2026-11-27` 已送达，但不是由定时自动发出的：08:30 和 08:50 两个报告定时都没有触发。
  - Claude 在 08:56 MYT 手动派发：先采集（[45919709677](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/45919709677)，partial，508 条），再发送（[45919808154](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/45919808154)）。
  - 结果：`report delivery=SENT`，`china status=ok sent=SENT`，`youtube status=ok items=18 sent=SENT`。
  - 早报为 AI 模式（`gemini-flash-latest`，brief-v5.4），33/34 来源正常，缺马新社。
- 定时采集：从 23:54 MYT 开启阶段 C 到 09:00 MYT，只触发过一次（22:58 UTC，对应 22:17 时段，晚了 41 分钟），成功。`health/schedule-start.json` 已记录 `schedule_from = 2026-11-26T22:17:00Z`。
- 已做：跑 keepalive 重新启用工作流；加后备定时（#50）。
- **已解决（D-016）：** Owner 选「2」。10:15 MYT 已在 Owner 的 Claude 账号上建立定时任务「Global Trend Radar 每日早报」：每天 08:40 MYT 派发采集和发送，周日另外派发周报。第一次运行在 2026-11-28 08:40 MYT。GitHub 自己的定时保留作保底。

## 🇨🇳 中国在流行 · 已上线（2026-11-27 00:15 MYT）

- D-015：早报不再放中国栏，改为在早报后面静音另发一条「🇨🇳 中国在流行」（#47、#48）。内容：
  - 中国热议（微博、百度）
  - 电视剧 5、电影 3、小说 3（百度热门榜）
  - 歌曲 5、App 5（Apple 中国区）
- live-check [45855719227](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/45855719227)：`baidu_teleplay` 10、`baidu_movie` 10、`baidu_novel` 30、`apple_music_cn` 25、`app_store_cn` 25，全部 ok。
- 真实预览 `preview-0009-2026-11-27`：
  - 第一次运行时，主早报已送达，之后的审计推送遇到一次 `git_operation_failed`（一次性错误），中国和 YouTube 两条没发出。
  - 用 `resume` 补发成功：`china status=ok sent=SENT`，`youtube status=ok`。
- 按预览修正（#48）：中国 App 只显示名称，宣传语改作用途；关闭中新网（`chinanews_rss`），因为它混进了外国新闻，不符合「要流行不要新闻」。

## 早报 v5 · 已上线 main，真实预览通过（2026-11-27 00:00 MYT）

- Owner 授权：「1.合并 2.你自己试看 3.先放着 4.做好了就打开」。Claude 审核后合并 #35、#36、#37，之后又补了 #38–#42：
  - #38：百度热搜；重定向诊断标签。
  - #39：跟随维基的 robots.txt 重定向。
  - #40、#41：按真实预览修正 AI 标签、歌名原文、App 短用途、天气中文、维基首页排除。
  - #42：Gemini 繁忙时等 30 秒再试一次。
  - #44、#45：热搜标签一律写中文事件，中文标签放宽到 12 个字；出报时也过滤维基首页。最终预览 `preview-2345`：AI 模式（brief-v5.4），30/30 来源正常，全部中文标签。
- main 上的 live-check [45848775026](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/45848775026) 全部通过。新来源结果：
  - `wikipedia_my`：17 条
  - `weibo_archive`：30 条
  - `chinanews_rss`：30 条
  - `baidu_hot`：30 条
- 真实预览已发到私聊：`preview-2327`、`preview-2330`、`preview-2334`、`weekly-preview-2331`。
  - `preview-2330`：AI 模式，30/30 来源正常，YouTube 18 条静音发送。
  - `preview-2334`：Gemini 返回 503，退回原文版，因此加了 #42 的重试。
  - 钥匙到期检查：`token_expiry status=ok`（响应头解析成功，离到期超过 14 天）。
- 暂缓：知乎（找不到还在更新的存档）。不接：B站（API 的 robots.txt 写着 `Disallow: /`）。
- 🆕 和周报要等每天自动发送开启后才开始累积数据。
- **待办**：`RADAR_STAGE` 改为 `c-scheduled`。变量接口被代理挡住，Claude 改不了，要 Owner 在 GitHub 页面改。

## 早报 v5 · C 周日热点周报（2026-11-26）

- 周报统计 MYT 周一至周日实际送达的早报。六栏覆盖持续热点、新冒头、歌曲、App、维基和中国热议，注明缺失日报。复用 Telegram 归档、续发与确认流程。周报使用独立编号，排除 YouTube。
- Windows 离线套件 195 项通过。周日 09:00 MYT 的 cron 随 C 待审，仅在 `main` 的阶段 C 生效。合并获批后以 `weekly-preview` 验证私聊效果，正式定时验收留到 Owner 启用后。 [周报操作](docs/operations.md#周日热点周报)

## 早报 v5 · B 马来西亚维基百科与中国热议（2026-11-26）

- 纳入马来西亚维基百科浏览榜、GitHub 微博公开存档和中新网 RSS。报告在维基采用备用日期时显示数据日期，在已知微博存档超过 48 小时未更新时提示停更。
- 知乎候选存档过旧，百度返回格式未核实，B 站热门 API 的 robots 禁止自动读取。B 等待 A 与 Claude 审核。合并后的真实 live-check、分钟数和私库每小时增量待验收。 [来源核查](docs/sources.md#早报-v5-新来源核查d-014)

## 早报 v5 · A 排版与投递准备（2026-11-26）

- PR A 实现等宽表格及折叠区、七天历史新上榜、YouTube 静音、钥匙提醒及 Gemini JSON 校验。新上榜比较 MYT 日界线前七天的已送达日报。旧日报无逐行记录时，只认能由实际发送链接确认的条目。
- Windows 本地 173 项离线测试通过。合成早报和 YouTube 各 1 段。真实 Telegram 排版和 GitHub 到期提示仍待 Claude 预览复核。
- PR B 处理维基百科和中国来源，PR C 处理周日周报。三个 Draft PR 分别提供离线验收，等待 Claude 审核与 Owner 预览确认。 [D-014 任务单](https://github.com/alex20230412-svg/global-trend-radar/issues/33)

## YouTube 热门 · 已启用，真实预览通过（2026-11-26）

- 按 D-013 接入官方 YouTube Data API 马来西亚 `mostPopular`。条目来自音乐、电影和游戏榜。主早报送达后独立发送一条，视频元数据只在当次进程使用，不进入归档、公开日志或 Gemini。 [Issue #28](https://github.com/alex20230412-svg/global-trend-radar/issues/28) · [功能说明](docs/youtube.md)
- Windows Python 3.14.4 本地 160 项测试通过，包含原有 137 项和新增 23 项。合成端到端测试核对 Gemini 请求、私库 Mock 的每次写入和公开日志。样本的 YouTube 消息为 1 段、311 个 UTF-16 单元。真实 API、密钥和私聊投递留待后续预览。新增费用 RM0。
- Claude 审核通过并合并（PR #30）。审核时补了一处：开关关闭时 YouTube 部分完全不动作（不读台账、不写审计），配置格式错误时记为 `invalid_config`。CI 共 162 项通过。
- Owner 已填 `YOUTUBE_API_KEY`（20:12 MYT）。Claude 用 PR #31 启用。
- 真实预览 `preview-2014-2026-11-26`（run 45817775056）：公开日志显示 `report delivery=SENT parts=1`、`youtube status=ok items=18 sent=SENT`。
- Claude 核对私库：YouTube 台账只有 `payload_hash` 和 `delivery_state`，审计只有状态码和数量；全库搜索没有 YouTube 链接或页脚文字。之后每天 08:30 的早报后会接着发 YouTube 一条。 [设置步骤](docs/operations.md#youtube-申请-key审核合并后再做)

## 中文早报与阶段 C · 等待 Owner 确认并切换 `c-scheduled`（2026-11-26）

- Owner 反馈第一份日报「完全看不懂」，D-011 改为在 Telegram 发中文早报（`radar/brief.py`）。
  - **AI 版**：Gemini 免费层，先试 Flash，超时或出错就换 Flash-Lite。
  - **兜底版**：中文栏目加原文标题。
  - **代码负责、不交给模型的部分**：合并体育、去重、限制条数；地区名单只由代码按数据填写；没有真实条目编号的行一律丢弃。
- 4 次真实预览暴露的问题都已修复：体育刷屏、同一事件重复、模型编造约 35 国的地区名单、Flash 超时后没有换备用模型（PR #20–#23）。最新预览为 AI 版、`gemini-flash-lite-latest`、brief-v2，24/24 来源正常。
- 阶段 C 代码已合并（PR #18、#19）：
  - 每小时 :17 采集，08:30 MYT 发早报，只在 `RADAR_STAGE=c-scheduled` 时运行；
  - 首次计划采集自动记录开始时间；
  - `keepalive.yml` 防 60 天停用；
  - 每源新闻 30 条、相关报道 2 条，容量 700 MiB 预警、900 MiB 停止。
- 下一步：Owner 确认早报看得懂后，把 `RADAR_STAGE` 改为 `c-scheduled`。新增费用 RM0。

## 阶段 B · 真实私库与 Telegram 实测通过（2026-11-26）

- Owner 完成凭证设置（`radar-live` environment、两个 secret、`RADAR_STAGE=b-manual`、私库关闭 Actions）。
- 真实采集：24/24 来源正常，334 条观测写入私库。同一小时重跑跳过全部来源，`rows_added=0`，校验和不变。
- Telegram：`bind_chat` → Owner 确认收到 → `confirm_bind`，结果为 `BOUND`；chat_id 只存私库。日报 `smoke-2026-11-26` 1 段 `SENT`。同日再次 send 不重发，`attempts` 仍为 1。
- 第一次 `bind_chat` 找不到 `/start`。Owner 在 Bot 私聊补发 `/start` 后成功，原因未核实。
- 实测容量：每小时观测压缩后约 76 KB，约 1.8 MB/天。按此推算约 9 个月会到 512 MiB 停止阈值，阶段 C 前需要定归档策略。
- 下一步：Owner 批准阶段 C（开启每小时采集与 08:30 MYT 日报的 cron），另开 PR 处理。cron 仍为注释。新增费用 RM0。

## Claude 收尾修订（PR #8）

- 日报改为手机友好的单段格式（`compact-v1`）：每个话题只出现一次，用 🚀（附量级变化）和 🆕 标记，行尾带地区与分类标签，来源状态压成一行页脚。合成样本由 2 段约 5,600 字降为 1 段约 1,300 字。完整排名快照不变。
- 未核准或关闭的来源不再让日报显示「降级」；只有已启用来源失败或过旧才算降级。
- 「为什么热」改由 Trends 条目的 `retain_related` 单一开关控制：批准后相关报道标题、链接和媒体名随观测存入私库并自动显示在话题下方；未批准时既不保存也不显示。删除了未接入生产的临时展示投影。
- robots fixture 换成 9 个主机 2026-11-26 的原文，测试允许与禁止的 URL、具名爬虫分组和 crawl-delay。
- 阶段 B 首次手动运行拆成「Owner 点按钮、看 Telegram」与「AI 核对私库」两栏。
- 离线 CI 每次额外打印合成日报，供审核者直接看到格式。

## 审核修订

- 来源默认以审核后的 `enabled` 和 `long_term` 为准，可用可选名单缩小范围。已把未来审批步骤收敛为只改批准条目的 `retention`。本轮批准前只有天气具备归档资格。
- Trends 链接按地区和词生成。跳过坏条目并保存计数，超过半数坏项时来源失败。跨小时迟到触发采进实际小时，计划槽和延迟写入私有审计。
- 公开日志只显示状态。私有审计记录异常类名、模块、行号及适用的来源 ID 和 HTTP 状态。浏览器绑定保留两个 Secret，先向唯一候选私聊发送通用消息，再由 Owner 确认。
- Linux PR 测试仅用合成样本与 Mock，检查锁定 wheel 安装，不读取 Secrets 或 Environment。V3 根据审核公开的 HN 原文规则片段、延迟值和历史结论建模。审核留言缺九份完整原文，证据范围限于重建 fixture（PR #8 已换成原文）。P2 临时相关新闻投影已通过离线验证（PR #8 改为 `retain_related` 单一开关并删除投影）。
- 修订后本地 Windows Python 3.14.4 套件 94 项通过。V1–V9 的逐项证据、Linux Actions 运行和完整的两段合成日报见 PR #7。 [Draft PR #7](https://github.com/alex20230412-svg/global-trend-radar/pull/7)

| 已交付 | 阶段 A 证据 |
| --- | --- |
| 14 个地区 Google Trends、4 个本地 RSS、HN、Bluesky、Mastodon、MET 气象的适配器 | 合成样本及 Mock 测试。GDELT 默认关闭。 [覆盖与来源条件](docs/sources.md) |
| 内容去重、跨小时真实观测、同槽只补失败来源、校验和、源失败与漏跑记录 | 离线流水、校验拒绝和临时本地 Git 写入竞争验证。 |
| MY 热搜、其他地区热搜、NEW 与 RISING 标记、分类标签、本地新闻、社交平台与气象 | 单段精简中文日报（compact-v1）、话题去重、来源页脚与 MYT 离线验证。 |
| Telegram 私聊、完整条目分段、逐段落盘、429 及 UNKNOWN 恢复 | 离线模拟 API 和中断，未配置凭证或发送真实消息。 |
| 08:30 MYT 日报与每小时采集的工作流、私有健康记录 | 已测试 YAML 门禁、共享队列和默认无 cron。带真实数据或投递的 Actions 尚待批准后验证。 |

## 实际离线结果

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -q
.venv/Scripts/python.exe -X utf8 -m pip check
.venv/Scripts/python.exe -X utf8 -m compileall -q radar tests tools
git diff --check
```

PR #8 的 Linux CI（ubuntu-24.04、CPython 3.14.10、哈希锁定 wheel）为 `Ran 99 tests … OK`，[run 45738527426](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/45738527426)。Claude 的本地环境缺少 httpx 等依赖且不能安装，只本地运行了 delivery 测试、编译和 `git diff --check`。

修订前初次阶段 A 交付为 73 项。修订后 94 项通过，约 1.91 秒，依赖一致性、编译与差异检查通过。13 个版本及 wheel 哈希固定，初次核对 PyPI 发行元数据时未返回生效漏洞公告。来源样本为合成或 Mock，实测来源仍为 L4 0 个、L5 0 个。阶段 A 新增费用 RM0。

## 阶段 B 和 C 待办

- Claude 审核、Owner 同意后合并本 PR。Claude 在 `main` 先做无业务凭证的实测，核对来源、新鲜度、同槽幂等与真实数据的一段日报。GDELT 结果单列，连通与后续审核均通过才启用。
- 全项通过后才通知 Owner 一次性设置 Bot 和专用 PAT。Owner 另行同意环境和阶段变量后，Claude 验证真实私聊和私库；凭证只留在 GitHub Environment。 [运行手册](docs/operations.md)
- 首 24 小时至少 20 个有效、持久化的计划采集槽，核对连续 3 天日报时间及第 7 天稳定性。
- 阶段 C 前处理两项长期运行问题：一是公开仓库 60 天无提交会停用定时任务，需要保活方案；二是私库容量。按估算每小时约 500 条观测，压缩后每天约 1 MB 级，加上 first-seen 分片持续增长，约一年会接近 512 MiB 停止阈值。阶段 B 先实测每小时实际字节数，再决定归档压缩或分片清理策略（未核实，仅估算）。 [凭证和首次手动测试](docs/operations.md)

华文覆盖目前仅有当今大马候选，主要社交平台或电商销量仍有缺口。GitHub 定时可能迟到、漏跑或因无活动停止。同一平台整体中断或 PAT 失效时，Telegram 告警可能无法安全提交。私库容量及 Git 历史删除的限制见运行手册。跨语言同义主题与全球绝对热度不在本轮能力范围。
