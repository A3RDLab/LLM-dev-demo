# 数据说明｜苏州家宽课堂

## 哪些数能引用

[public_stats.csv](public_stats.csv) 保存指标、范围、年末时点、单位为万户的数值和可核查链接。只录入公开汇总数字。

| 范围 | 指标 | 年末值及来源 | 用法 |
|---|---|---|---|
| 苏州市全行业 | 固定互联网宽带接入用户 | [2023 年 757.46 万户](https://tjj.suzhou.gov.cn/sztjj/tjgb/202403/44c648294e5e4275aa371908e6b199bc.shtml)、[2024 年 802.0 万户](https://tjj.suzhou.gov.cn/sztjj/tjgb/202504/c77512c90a144784beba4870a6b5cc0d.shtml)、[2025 年 869.5 万户](https://tjj.suzhou.gov.cn/sztjj/tjgb/202604/3dc4b574cabd4e86b36ec5d3280e927c.shtml) | 练习按年比较。包含多家运营商，不能据此推算苏州移动家庭宽带户数。 |
| 中国移动全国 | 家庭宽带客户及其中千兆客户 | [中国移动 2024 年年度报告](https://www.chinamobileltd.com/sc/ir/reports/ar2024_ashare.pdf#page=13)披露约 2.78 亿户和 0.99 亿户 | 以两项约数的比值给模拟台账分配千兆档。1,000 户中取 356 户，其余档位及地区分布仅供练习。 |

排障用语参考[北京移动宽带无法上网指引](https://service.bj.10086.cn/m/mbjyd/kdzz/page3.html)中关于光信号灯的说明，以及[华为接入网故障定界说明](https://info.support.huawei.com/network/ptmngsys/Web/tsrev_access/cn/content/access/20_gpononu_frequently_goes_online_and_offline/trouble_510801.html)中的端口、终端和告警关系。这些材料用来设计提问与证据字段。**30 分钟、3 户、分流优先级、班组映射及流程均为课堂自拟**，实际业务须由所属单位确认。

## 数据怎样连起来

除公开汇总外，所有来话、账号、站点、端口、时间、工单和回访均为合成数据。使用苏州地名做背景，虚构的小区名即使重名亦属巧合。未使用内部工单或脱敏客户记录。时间均为北京时间，格式为 `YYYY-MM-DD HH:MM:SS`。

| SQLite 表 / Excel 页 | 一行代表 | 关联和口径 |
|---|---|---|
| [calls](calls.csv) | 一次报障接触，含热线和在线客服 | `case_id` 唯一。用 `received_at` 固定时点，`verified=1` 表示已核验。一个账号可能多次报障。 |
| [access](access.csv) | 一个宽带账号的接入映射 | `account` 连接 calls、orders。一个 PON 端口可接多台用户侧光网络单元（ONU）。`onu_id` 在同一端口内唯一。课堂时段假设映射不变。 |
| [alarms](alarms.csv) | 一条端口告警 | 用 `pon_id` 连接 access。满足 `raised_at <= t` 且 `cleared_at > t` 或尚未清除。 |
| [orders](orders.csv) | 一张维修工单 | `order_id` 唯一。按账号匹配，创建时间含端点，办结时间不含端点，空值表示尚未办结。 |
| [callbacks](callbacks.csv) | 一次事后回访 | 用 `case_id` 关联，一次报障可有多次回访。按 `contacted_at` 排序，不能把后来结果喂给受理工具。 |
| [public_stats](public_stats.csv) | 一个公开统计指标 | 按 `scope`、`year` 和 `metric` 筛选。不得与模拟台账混算故障率、市占率或投入产出。 |

`SZ-001` 是来话编号，`H001` 是账号，`AL-071` 是告警号，`WO-501` 是维修单号。一个编号不能代替另一个。有效报障要求身份核验通过且能匹配到非空的 PON 端口。只有账号匹配、端口为空时转人工补核。H099 故意缺映射，SZ-004 故意未核验。

[reference.csv](reference.csv) 单独保存人工设计的抽取标注和分流验收值。布尔字段 1 为是，0 为否，留空表示未知。参考字段供离线回放使用，`expected_action` 只作验收，不进模型、练习数据库或工作簿。演练页内嵌了判断结果和事后记录，适合互动教学，不适合保密考试。

## 如何复现与替换

- 6 月 7 日有 16 条多轮来话供逐案演练。6 月 1–6 日的 216 条 `BG-` 接触由 [dataset.py](dataset.py) 使用固定种子 20260607 生成，包含 31 次同日复报。背景样本只用于问数，未逐条标注。六天与第七天的选样方式不同，不能据此判断真实业务趋势。
- 在仓库根目录运行 `python prepare_data.py` 重建投屏页和 SQLite。加 `--xlsx` 同时刷新 Excel。导出覆盖对应的生成文件，源数据不变。打包结果均在 `output/`，不提交 Git。
- 甲方如提供授权样本，先由业务方确认核验状态、端口映射生效时间、告警范围、复报口径、班组分工和操作权限。优先在其指定环境内处理，移除直接标识和自由文本里的个人信息，用一致的代号保留关联，成组平移时间以保留时间差。先替换少量同结构案例、标注和 SOP，使用 `--check` 对照人工分流。需要全量替换时关闭背景生成并同步调整基准测试。课堂 SQL 库和导出页都包含整批明细，不具备生产访问控制。
