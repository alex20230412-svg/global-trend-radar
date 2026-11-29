# #55 金价来源核查与未完成事项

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
