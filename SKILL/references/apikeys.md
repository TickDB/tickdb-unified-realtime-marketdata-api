# API Key 套餐与到期查询

用户问套餐、状态或到期日时查账户。用户问在线连接数量、订阅了哪些标的或频道时查下方的连接订阅。两者都只使用用户自己的正式 Key，按需调用。

`GET https://api.tickdb.ai/v1/apikeys/subscriptions`

用途：查询当前认证账户下返回的 API Key 列表、套餐、状态及到期情况。使用用户提供的正式 Key，通过必填请求头 `X-API-Key` 认证；无需登录网页。不传查询参数或请求体。

```bash
curl --request GET "https://api.tickdb.ai/v1/apikeys/subscriptions" \
  --header "X-API-Key: YOUR_API_KEY"
```

这是账户查询，不能自动获取公共试用 Key 代替用户的账户凭据。未提供本人账户 Key 时，请用户提供已配置的环境变量名或凭据路径。除非用户要求查询套餐或到期情况，不要为普通行情查询额外调用该端点。

## 响应字段

成功需 HTTP 200 且 `code=0`，主数据为 `response.data`：

| 字段 | 说明 |
|---|---|
| server_time | 服务端计算时间，RFC3339，解析时保留时区与小数秒 |
| total | 本次返回的 Key 数量 |
| api_keys[] | API Key 记录数组，不是只有本次认证 Key 的单条对象 |
| api_keys[].key_prefix | Key 前缀，用于辅助识别；不能拼接、还原或用作认证 Key |
| api_keys[].name | Key 名称 |
| api_keys[].plan | 套餐名称；例如 professional，不将示例当作完整枚举 |
| api_keys[].status | active（有效）、expired（已过期）、suspended（暂停）、revoked（已撤销） |
| api_keys[].expires_at | 到期时间，RFC3339，未设置时为 `null` |
| api_keys[].remaining_seconds | 以服务端时间计算的剩余秒数，已过期为 0，未设置到期时间时为 `null` |
| api_keys[].created_at | 创建时间，RFC3339 |

## 展示和错误处理

- 默认展示名称、必要的脱敏识别、套餐、原始状态、到期时间和剩余时长，不显示 user_id、记录 ID 或完整 Key；不把原始账户响应保存到日志或报告。
- 用 `server_time` 解读 `remaining_seconds`；天数可按 86400 秒换算并注明取整方式。到期时间可以转换为用户时区，须标明时区，不能用本机日期代替服务端计算时间。
- 不按列表顺序、名称或前缀唯一性猜测“当前使用的 Key”；如果无法唯一匹配用户所指记录，应先澄清。
- 不因 status=active 就承诺所有市场、接口或配额均可用；本端点不是完整权限清单。null、未知状态或未说明的长期有效形式按原值说明，不推断为永久有效。
- 空列表说明本次返回零条，不能改称认证失败。HTTP 401/1002 表示缺认证；401/1001（含已知文本业务码）表示无效或已过期；其余按 [HTTP 错误参考](errors.md) 处理，不自动切换试用 Key。
- 本端点仅查询，不支持创建、续费、撤销、修改 Key，也不会自行建立定时提醒。

## 当前 Key 的连接订阅

`GET /v1/connections/subscriptions` 只读查询建立连接时使用的那把 Key。它必须已开启 HTTP 访问权限，通过 `X-API-Key` 请求头传入，无查询参数或请求体。同一账户下其他 Key 的连接不在结果中。无需建立 WebSocket 连接。

- 成功时读 `data.connection_count` 和 `data.subscription_count`。在线数包含空闲连接，订阅数包含正在处理的条目。没有连接时两个计数为 0，`data.connections` 为 `[]`。
- 遍历 `data.connections[].subscriptions[]`。每个连接按标的或市场集合、频道分别计数，切勿跨连接去重。单标的读 `symbol`、`type`，整组订阅读 `universe`，不要展开成分股。`channel` 是频道，`status` 为 `subscribing` 表示处理中，`subscribed` 表示已登记。尚在排队的请求可能暂未列出。
- 只汇报必要的计数、标的、频道与状态。用「连接 1」等序号替代连接标识。禁止打印、记录或转发 Key、`api_key_id`、`connection_id`、请求头及原始响应。已登记不能证明收到了行情。
- HTTP 503 和 `SUBSCRIPTIONS_UNAVAILABLE` 表示暂时无法取得完整列表。说明状态未知，稍后有限重试。401 检查认证，403 检查 HTTP 权限，429 降频。失败时不能报告零订阅。
