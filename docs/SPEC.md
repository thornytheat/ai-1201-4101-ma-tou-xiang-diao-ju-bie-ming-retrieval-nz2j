# 码头箱吊具别名检索接口与数据

RRF 合并文字和配件标签召回，配件按证书、载荷和停机预计时间排列。

## 请求与回复

`POST /api/fittings/lookup` 传入 `query`、整数 Unix 秒 `at`、可选 `request_id`、`limit`、`revision`、`previous` 和 `options`。`quay` 选择查询区，示例用 `east`。`options.lift_envelope` 可加边界条件。`spreader_series_filter` 只能选择发布配置登记的来源。完整可运行请求在 `sample_data/request.json`。

输出结果包含判定时刻、发布版、当前生效版、状态、候选脱落原因与结果凭据。每个 `terminal_yard` 都指向明确的行版本。业务测量字段可随记录携带 `design_load_tonnes`、`transverse_clearance_mm`、`safety_margin_pct`、`downtime_minutes`。额外计算值 `lift_reserve_tonnes` 的单位是 `tonnes`，并注明规则版本和参与计算的观察批次。

搜索尽量使用发布版与请求时刻确定的输入。相同请求标识携带不同内容或跨当前版本重放时返回 409。分页游标随目录版本失效。问答引用以 Unicode 字符位置切取原文。

## 发布与查询状态

持久化采用SQLite WAL 增量链和逐记录倒排变更。`base` 控制预期版本，`operation_id` 使写入可重试。`upsert` 写入完整行，`remove` 从目录中撤下，`ban` 是不可由回滚恢复的撤销。`settings` 是合并进版本配置的完整顶层字段集合。普通有效窗口统一使用左闭右开区间。`POST /api/rollbacks` 需要 `base`、`to` 与 `operation_id`，回滚生成新版本。

`GET /healthz` 返回就绪状态和版本。`GET /routes` 返回已启用接口。读取请求须用 `application/json`，变更通过环境变量配置的操作员凭据授权。成功为 200，校验错误包含 `error` 与 `message`，过期游标和状态冲突为 409。

## 词典预演与分码头发布

`lift_envelope_aliases` 是全局别名词典，`lift_envelope_alias_scopes` 把别名限定到具体码头：查询按 `quay` 选项合并全局词典与本码头词典。词库员从 `POST /api/lexicon/rehearsals` 提交一批新简称和已验收的现场查单：`base` 对准当前发布版，`operation_id` 使预演可重试，`aliases` 是新简称映射，`orders` 是验收查单（`query`、`at`、可选 `options.quay`、验收首选 `accepted`）。预演逐码头重放查单：候选词典下首选吊具保持不变的码头进入 `adopt`，被换掉的进入 `hold`；没写码头的交接单只报告各码头命中（`unscoped`），不作裁决依据。裁决同时列出 `divergent_aliases`——上线后各码头解析不一致的简称。预演只写裁决记录，现场检索保持原版词典。

`POST /api/lexicon/commits` 以 `ruling` 加 `operation_id` 发布裁决：裁决必须仍处 `open`，且其基准版等于当前发布版，否则 409（`stale-ruling` 或 `ruling-closed`）；目录在预演后被改动时旧裁决不得用于发布。发布只把新简称写进 `adopt` 码头的词典范围。`POST /api/lexicon/cancellations` 中止未发布的裁决，已发布的裁决返回 409。查询没写 `quay` 且命中各码头解析不一致的简称时，返回 422 `ambiguous-alias`，需指明码头后重查。
