> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 码头箱吊具别名检索

港区配件调度员维护集装箱吊具型号台账，生成经箱型与载荷校验的吊具替用单。箱型或额定值写进查询后，词典扩展保护数字型号。只把有效证书、声明载荷和备用裕度齐全的吊具列给调度员。

## 快速运行

在工程根目录执行以下命令。Python 使用 3.11，运行只需要标准库。

```sh
PYTHONPATH=src python3 -m quay_fittings demo
PYTHONPATH=src python3 -m quay_fittings seed
PYTHONPATH=src python3 -m quay_fittings request sample_data/request.json
PYTHONPATH=src python3 -m unittest
```

`demo` 单次输出正常请求、增量变更、异常结果和回滚结果，使用临时目录。演示查询为 `tlck`。额定值变成无法解析的文本后，返回经办台和过滤原因。

容器启动后可查看服务状态及当前发布版。

```sh
docker compose up -d --build
curl -sf http://127.0.0.1:18200/healthz
curl -sf http://127.0.0.1:18200/routes
curl -sf http://127.0.0.1:18200/api/fittings/lookup \
  -H 'Content-Type: application/json' --data-binary @sample_data/request.json
```

`seed`、`request`、`publish`、`rollback`、`rehearse`、`commit`、`cancel`、`health`、`routes`、`serve` 可通过 `python3 -m quay_fittings --help` 查看。`--db` 指定持久化位置，默认 `var/catalog.sqlite`。Compose 数据存放在命名卷中，重建服务容器后仍有效。支持具备 pytest 的环境直接执行 `pytest -q`。

词典上线走预演流程：`rehearse sample_data/lexicon_batch.json` 以验收查单逐码头裁决新简称，`commit` 只把新词发布到裁决通过的码头，`cancel` 中止未发布的裁决。

## 使用说明

- [接口、数据和发布约定](docs/SPEC.md)
- [业务模块与边界操作](docs/DEPTH.md)
- [实际演练步骤](docs/OPERATIONS.md)
- [维护时的隐私与权限约定](docs/ACCESS.md)
