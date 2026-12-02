# #55 金价来源核查与未完成事项

## 2026-12-02 · D-018：只在马来西亚日报放马来西亚金价（Claude）

- Owner 选 A：马来西亚日报加一行金价；中国日报不放金价，也不做两国比较。中国来源（下面各项）都没有通过，等找到并核实后再议。
- 数字：BNM Kijang Emas 1 oz（99.99%，31.105 g）买卖中间价 ÷ 31.105 = 每克 RM；再用 BNM 17:00 美元中间价换成 US$。全部由程序计算，Gemini 不接触。
- 读法：每天出日报时读一次 `api.bnm.gov.my`（先查 robots，带 `Accept: application/vnd.BNM.API.v1+json`）；美元汇率读不到时改读 data.gov.my 的同一张 17:00 表。读不到就显示「今天读不到 BNM 金价」，日报照常发出。报价超过 4 天显示「已超过 4 天，暂不显示」；汇率缺失只显示令吉。
- 冻结：读到的数字和错误代码存进当天的报告存档（`gold` 字段），补发时不会重读。
- 开关：`config/gold.yaml` 的 `enabled`。先在 main 上跑 live-check（会多一行 `gold state=...`）核对真实数字，确认后才打开。
- 2026-12-02 实测：live-check [46894050392](https://github.com/alex20230412-svg/global-trend-radar/actions/runs/46894050392) 读到 12/2 Kijang Emas 1 oz 买 RM15,178、卖 RM15,819，每克中间价 RM498.26；BNM 17:00 美元 4.1635，每克约 US$119.67。之后打开开关。


2026-11-29；Owner 允许另找真实本地投资金来源。当前仅离线计算基础，配置默认关闭，**无网络读取和生产接线**。

| 来源 | 结论 |
| --- | --- |
| [BNM Kijang Emas 日频](https://data.bnm.gov.my/data-catalogue/kijang_emas_daily) | 官方数据目录截至 11/27，1 oz 买卖价，提供 CSV/Parquet。按 Owner 指定中间价 /31.105 g；[BNM 新网站公告](https://www.bnm.gov.my/news-publications/all-news/introducing-the-new-bnm-website-and-bnm-open-data-site/) 11/27 发布 v2 API。旧 API 与 robots 此环境读取失败，具体 v2 端点、字段与实际响应仍需验证。 |
| [BNM 17:00 日汇率](https://data.bnm.gov.my/data-catalogue/exchangerates_daily_1700) | 官方数据目录及 middle rate；同日 MYR/USD 和 MYR/CNY 计算交叉汇率，注意 API 的 quote/unit；未实测。 |
| [BNM 数据使用条款](https://data.bnm.gov.my/terms-of-use) | BNM 为主要编制者的标注数据允许免费复用，需署名及条款链接；不转授第三方权利。确认具体数据来源标签后使用。 |
| [ECB 统计复用条件](https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html) | 公开统计注明来源可免费复用；备用汇率需验证同一日期 USD/MYR/CNY 实际响应。 |
| [SGE 行情产品服务](https://www.sge.com.cn/sjzx/rzxxs) | 交易行情使用有许可限制，robots 未读到，不接。 |
| [世界黄金协会](https://www.gold.org/terms-and-conditions) | 条款限制抓取、再使用及第三方行情，不接。 |
| [时代金价开放数据](https://www.jidaikuan.com.cn/shuju/) | 虽声明 CC BY 4.0，但字段说明国内价=国际金价×汇率/盎司，金条为固定加价模型，不是真实中国本地报价；拒绝。 |
| [GoldAPI](https://www.gold-api.cn/) | 技术服务非行情授权，免费/授权范围不足；不接。其他汇总/镜像尚未核实上游许可、报价真实性、时效和 robots，不接。 |

当前 gold.py 只接收已验证、规范化输入；不读取 SGE 或代理。中国来源必须为真实投资金报价，不得换成首饰金、国际金价人民币换算、模型价。具体产品不同须注明，不得称套利利润。

后续：核实 BNM v2 API/ECB 数据字段、robots 与最新报价；找到中国本地投资金合法免费来源或许可，注明产品、纯度、报价口径、日期与来源。完成只读 live-check 方案及固定白名单、超时和容量检查；再接入日报共用冻结快照及周报历史，增加故障隔离/归档/真实验证。配置 enabled=false 是占位安全开关，**单独改 true 不会启动采集**，不应视为已完成金价模块。不得自行更改 main/Secrets/调度或新增费用。


## 2026-11-29 追加核查（Owner 要求 ChatGPT 独立继续）
- BNM 官方 [金币仪表盘](https://data.bnm.gov.my/dashboards/kijang-emas) 明确显示 11/27 1oz 卖 RM15,605、买 RM14,983。官方开放 [金币 CSV](https://data.bnm.gov.my/dataset/kijang_emas_daily.csv) 和 [17:00 汇率 CSV](https://data.bnm.gov.my/dataset/exchangerates_daily_1700.csv) 数据目录已确认 11/27 更新、下一次 11/30，CSV 在本浏览器工具不支持内容类型，不能声称字段实测。官方 [FAQ](https://apikijangportal.bnm.gov.my/faq) 确认 OpenAPI 免费，v1 请求需指定 Accept；v2 及 robots 未能读取。优先验证官方 API，而非第三方 MCP。
- 中国新增候选：[小小API](https://xxapi.cn/doc/goldprice) 提供无需密钥的银行金条接口，样例有银行名及价格，但该数组无报价日期、纯度、上游来源证明；实际 API 与 robots 本次无法读取，不启用。[建行公开行情](https://ccb.cn/chn/home/gjs_sp/scxq/index.shtml) 有标准建行金，但网站声明限制内容复用且 robots 无法确认；不启用。[工行如意金](https://www.icbc.com.cn/column/1438058326469788011.html) 有每日挂牌价产品介绍，未找到可核实的免费价格数据接口。[上海有色网](https://m.smm.cn/) 明示未获书面授权不得自动采集/使用，排除。[生意社](https://www.100ppi.com/news/detail-20261110-6468194.html) 基准价为模型指导价，不等同真实交易所收盘；[XAU Daily](https://xaudaily.com/en/data/) 虽提供 CC BY 4.0 JSON，但 au 是上期所连续期货，不是上金所现货，排除。免费转载 SGE 仍需核对上游许可，不能当成绕开限制的办法。
- 目前没有通过的中国来源；保留金价关闭，不能计算两国差价。未修改生产、未采集或保存限制来源数据。
- 周报预览：已更新 tools/sample_weekly.py 使无凭证 CI 渲染两份合成周报；正式 Telegram 只允许 main 工作流使用现有 radar-live environment。当前 Draft 不能真实发送，需 Owner 自行合并后从 Radar report 执行 weekly-preview，保持正式周报台账不变。当前连接仅支持读取/重跑既有 Actions，无 workflow_dispatch 操作，不会重跑正式报告代替预览。
