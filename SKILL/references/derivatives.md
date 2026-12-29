# 美股期权、美国期货与历史逐笔

以下均为 HTTP GET。通过 `X-API-Key` 使用用户自己的正式 Key。示例代码用于说明参数，实际查询前按目录和目标日期选合约，不能假定示例仍在交易。行情权限取决于该 Key，发现产品不代表可取行情。

## 先选择标的或合约

| 任务 | 请求示例 | 取值 |
|---|---|---|
| 找可查的美股期权标的 | `/v1/symbols/available?market=US&type=options` | `data.products[].symbol` 是标的，如 `NVDA` 或 `SPX` |
| 找 NVDA 看涨合约 | `/v1/market/options/contracts?symbol=NVDA&expiration_date=2027-01-04&strike_price=132&contract_type=call` | `data.products[].symbol` 是完整合约，如 `NVDA270104C00132000` |
| 查已知合约的快照 | `/v1/market/options/snapshot?symbols=NVDA270104C00132000` | `data[]` 按 `details.symbol` 匹配 |
| 查某个标的的期权链报价 | `/v1/market/options/snapshot/chain?symbol=NVDA&contract_type=call&strike_price_min=130&strike_price_max=135&limit=10` | `data.results[]` 按到期日、行权价、方向筛选 |
| 找 CME 股指期货 | `/v1/symbols/available?market=US&type=futures&exchange=CME&category=equity` | `data.products[].symbol` 是美国期货合约原码，如 `ESH7` |

## 期权目录与快照

目录和整链快照都要求 `symbol` 为单个标的代码，最长 64 字符。股票标的使用 `NVDA`，不要带正股后缀。`contract_type` 可选 `call`（看涨）或 `put`（看跌），省略查询两种方向。

- 到期日用 `expiration_date` 精确匹配，或用 `expiration_date_from`、`expiration_date_to` 指定范围，格式为 `YYYY-MM-DD`。精确值与范围互斥。
- 行权价用 `strike_price` 精确匹配，或用 `strike_price_min`、`strike_price_max` 指定范围。接受非负小数，精确值与范围互斥。两类范围都可只给一端，含边界，下限不能大于上限。
- **合约目录**只返回合约信息。`expired=false` 是默认值，查已到期合约传 `expired=true`。`limit` 默认 100，范围 1–1000。`offset` 默认 0，范围 0–20000。保持筛选条件，读取 `data.pagination`，下一次使用 `offset + count`。达到 `total` 或 `count=0` 时停止。下一页将超过 20000 时按到期日或行权价拆分，避免重叠。产品目录使用同样的 `offset + count` 规则。
- **整链快照**按筛选条件返回行情。`limit` 默认 100，范围 1–250。首页不传 `cursor`，续页把非空 `data.next_cursor` 原样交给 URL 参数编码器，保持标的、筛选和 `limit` 不变。空字符串表示结束。游标失效或筛选变更后从首页重新查。不要传 `expired` 或 `offset`。
- **已知合约快照**只传 `symbols`，一次 1–50 个完整代码，英文逗号分隔。重复代码占用请求名额，结果只返回一次。即使只查一张也用复数。检查顶层 `unavailable_symbols`，分开报告缺失合约与成功结果，不按请求顺序匹配。

### 解读期权行情

目录读取 `products[]`，快照读取每项的 `details`。其中 `symbol` 为完整合约，`underlying_symbol` 为实际标的。根代码 `SPXW` 的标的可能是 `SPX`，不要直接截取代码推断。读取 `contract_type`、`expiration_date`、`strike_price`、`exercise_style` 和 `shares_per_contract`，不要把每张股数当作所有指数合约的乘数。需正股价格时另查 `/v1/market/ticker?symbols=NVDA.US`。

| 字段 | 用法 |
|---|---|
| `day.open/high/low/close`、`day.prev_close` | 开高低收和前收。盘中 `close` 可能与最新成交不同 |
| `day.price_change`、`day.price_change_percent`、`day.volume` | 涨跌额、涨跌幅和当日累计张数。`-17` 表示下跌 17%，不用再次乘 100 |
| `last_quote.bid_price`、`bid_quantity`、`ask_price`、`ask_quantity`、`midpoint` | 买一价和张数、卖一价和张数及中间价。`bid_exchange` 和 `ask_exchange` 为交易所代码 |
| `last_trade.price`、`quantity`、`exchange`、`conditions` | 最近成交价、张数、交易所和成交条件 |
| `greeks.delta/gamma/theta/vega` | 价格对标的变动的敏感度、Delta 的变化、时间和隐含波动率的影响 |
| `implied_volatility`、`open_interest` | 隐含波动率以小数表示，`0.245` 为 24.5%。未平仓张数与当日成交量分别统计 |
| `break_even_price`、`fair_market_value` | 到期盈亏平衡标的价和估计公允价值 |

`last_quote.timestamp` 是报价更新时间，`last_trade.timestamp` 是最近一笔成交消息的接收时间。`timestamp` 为 Unix 毫秒整数，`timestamp_ns` 为同一时刻的纳秒字符串，保留字符串或转为任意精度整数，避免浮点精度损失。公允价值使用 `fair_market_value_timestamp` 和 `fair_market_value_timestamp_ns`。整链结果还可包含 `day.vwap`、`day.timestamp` 和 `day.timestamp_ns`。对象为空、字段缺失或为 `null` 时明确说明数据不可用，不补零。

## 美国期货与通用行情

用 `market=US&type=futures` 查目录，`exchange` 和 `category` 均可选，结果中也可能返回这两个字段。交易所包括 `CME`、`CBOT`、`NYMEX`、`COMEX`。类目包括 `equity` 股指与权益、`energy` 能源、`metals` 金属、`agricultural` 农产品、`foreign_exchange` 外汇、`interest_rate` 利率、`freight` 航运、`weather` 天气、`commodity_index` 商品指数、`housing` 房地产。

美国期货用目录原码如 `ESH7`、`CLG7`。换月时重新选择未到期合约，历史查询用目标时段对应合约。不要加 `.US` 或套用中国期货的连续合约后缀。到期后最近成交可能停留在最后交易日。

| 请求示例 | 读数注意事项 |
|---|---|
| `/v1/market/ticker?symbols=ESH7&type=futures` | 美国期货 `prev_close` 采用上个时段结算价。期权行情的 `timestamp` 为最近成交时间 |
| `/v1/market/depth?symbol=NVDA270104C00132000&type=options` | 美股期权和美国期货每侧至多一档，空侧表示暂无报价。期权可返回字符串 `midpoint` |
| `/v1/market/kline?symbol=ESH7&type=futures&interval=1d&limit=5` | 历史 K 线按单个合约查询。部分期货返回 `open_interest` |
| `/v1/market/kline/latest?symbols=NVDA270104C00132000&type=options&interval=5m` | 最新 K 线可批量查，期权成交量单位为张 |
| `/v1/market/trades?symbol=ESH7&type=futures&limit=20` | 省略时间条件查询最近成交，默认 100，最多 1000 条 |

上述五个接口均使用完整合约代码。美股期权传 `type=options`，美国期货传 `type=futures`。`ticker` 与 `kline/latest` 用 `symbols`，每次最多 50 个，其余用 `symbol` 查单个合约。不要给衍生品套用股票复权参数。

## 历史逐笔

`GET /v1/market/trades` 每次查询一个合约。下面两种时间条件只能选一种。

- 按日期传 `date=YYYYMMDD`。例如 `/v1/market/trades?symbol=SPY261222C00725000&type=options&date=20261222&limit=3` 查询成交日的前三笔。成交日与合约到期日是独立条件。
- 按范围同时传 `start_time` 和 `end_time`，使用含时区的 RFC 3339 或 Unix 毫秒。含两端且结束须晚于开始。例如 `/v1/market/trades?symbol=ESZ6&type=futures&start_time=1796394607000&end_time=1796394667000&limit=25` 取区间内最后 25 笔。

历史 `limit` 默认 1000，范围 1–10000。下表是单次查询窗口上限，账户权限和数据覆盖仍可能限制可查范围。

| 市场 | `date` 含义 | 最大范围 | 超过 `limit` 时 |
|---|---|---|---|
| 美股期权 | 成交日 | 起止日期相隔 365 天 | 取最早记录 |
| 中国期货 | 交易日，含归属该日的夜盘 | 北京时间起止日期相隔 365 天 | 取最近记录 |
| 美国期货 | 交易时段结束日 | 365 × 24 小时 | 取最近记录 |

历史结果 `data.trades[]` 按时间升序排列。HTTP 200、`code=0` 和空数组表示该时段无成交。结果达到上限时可能不完整，按更短时间窗口拆分，妥善处理重叠边界。`id` 按字符串读取，不能只按 `timestamp` 去重。若同一最小时间单位仍达到上限，应说明无法确认完整性。

时间戳为 UTC Unix 毫秒。美股期权数量以张为单位。中国期货历史逐笔支持月份合约和主力连续合约，数量以手为单位，`time_precision=second` 表示只精确到秒，方向不明时 `side=unknown`。
