# 码头箱吊具别名检索运行演练

当港区配件调度员验证一次变更时，先用命令行运行 `PYTHONPATH=src python3 -m quay_fittings demo`，核对初始回执和异常回执的 `release` 与 `state`。正常请求为 `tlck`。额定值变成无法解析的文本后，返回经办台和过滤原因。

随后启动容器并调用 `/api/fittings/lookup`。用样例请求确认当前版本和 `terminal_yard`，再用管理员凭据发布 `sample_data/amendment.json`。正常场景返回 `substitution-ready`。样例事故后预期状态为 `refer-to-rigging`，恢复请求预期为 `substitution-ready`。

完成时，检查正常与事故状态的原因和观测版本都能对账。重新启动同一数据目录，确认服务继续读取最后版本。遇到 409 时先读取 `/healthz`，审查操作的版本与标识再决定重试。
