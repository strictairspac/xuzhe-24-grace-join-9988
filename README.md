# 泊灯摄影棚·租赁布景归还清单

基础设施 / 数据库 · Grace 哈希等值连接与偏斜分区处理 · 小型纯后端服务

泊灯摄影棚的 11 人置景组在跨棚拍摄后核对租出的布景。上游由置景仓交付送抵单，租赁商送回返库验收单，场务将扣款或退押金依据交给制片会计。原先用表格首条匹配，会遗漏同租签的多张回单，把缺签当作同一租签，也会在集中退回大批墙片时悄悄覆盖同键回单。

## 模块

1. 置景送抵单
2. 返库验收单
3. 预算内候选连接
4. 退押金与人工复核交接

## 核心机制

按租签 BLAKE2s 散列把两侧写进 MySQL 临时分区，逐分区由较小侧建表。倾斜分区按建表预算分页，每页重新扫描对侧。以原生等值 JOIN 双向核对候选对，只有一对一、数量相同且状况完好的记录可进入退押金清单。

预算按搭建哈希表的行数计，探测和候选写回各使用同样大小的缓冲。每侧最多 96 张单，导出至多展示前 100 个候选对，数据库对全部候选做精确比对。租签缺失时不参加等值连接。清单提供退押金建议，不执行扣款或支付。

## 启动

```bash
cp .env.example .env
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_demo
```

API 网关 `http://127.0.0.1:18263`。直接后端端口为 `19263`，数据库端口为 `17763`。
查看 `/health`、`/api/profile` 和 `/openapi.json`。各端口默认仅监听本地回环地址。

| 服务 | 职责 |
|---|---|
| gateway | NGINX API 反向代理 |
| backend | Python 3.11、FastAPI、Pydantic、SQLAlchemy |
| worker | SQL 持久队列、业务执行和运行证据 |
| db | MySQL 8.0 / 输入、任务、证据和审计 |
| redis | Worker 心跳与依赖健康 |

## 演示权限

三个账户共用本地演示密码 `Xuzhe-lab-2026`。关闭 `SEED_DEMO` 后启动时跳过演示种子。
如需接入其他客户端，使用实际配置覆盖示例签名密钥及数据库口令。

| 账户 | 能力 |
|---|---|
| `viewer@demo.local` | 读取输入、任务和下载已完成证据 |
| `operator@demo.local` | 读取并提交输入和执行任务 |
| `admin@demo.local` | 以上权限及读取审计记录 |

## 分页收单与预约核对

置景仓与租赁商各自先报页数，再分几次寄送送抵单和返库验收单；末页可以先到。场务在收齐之前随时可以预约核对，每次寄页或预约都只推进状态，不会提前排队。

| 接口 | 作用 |
|---|---|
| `POST /api/intakes` | 按 `batch_key` 预约核对，登记 `label`、双方 `pages_declared`、`partition_count` 与 `build_rows` |
| `POST /api/intakes/{id}/pages` | 收一张页，带 `side`、`page_number`、`page_count` 与 `slips` |
| `GET /api/intakes/{id}` | 查看各侧已收页、缺页、重复单号、预约状态与对应任务 |
| `POST /api/intakes/{id}/schedule` | 收齐后补排或排队失败后重试 |
| `GET /api/intakes` | 列出预约 |

收单规则：

1. 每张页声明的 `page_count` 必须与预约页数一致；页号必须落在 `1..页数`。
2. 同一侧同一页原样重试返回 200 且不重复收单；内容变了返回 409，请寄件方重寄。
3. 单号在同一侧的跨页或同页重复会使该预约停留在 `waiting`，清单给出 `duplicate_slip_ids`。
4. 缺页、重复单号、两侧都没有单子时预约不排；全部就绪时只排一次，末页同时到达或收齐后再预约也只排这一批一次。
5. 排队失败时已收的页保留，状态为 `scheduling_failed`；用原预约号 `POST .../schedule` 重试，成功前已收页不丢，运行结果仍然挂在同一预约上。

预约返回的 `run` 与 `GET /api/runs/{run_id}` 相同，可直接用原预约号查询运行结果。

## 业务交班剧本

1. 访问 `http://127.0.0.1:18263/health`，确认数据库与 worker 就绪。
2. POST `/api/auth/login` 取得操作员 JWT。随后的鉴权请求使用 `Authorization: Bearer <access_token>`。
3. GET `/api/batches` 获取交班样本 ID，再 GET `/api/batches/{id}` 读取输入和校验和。
4. POST `/api/batches` 保存这次交班快照，请求示例如下。
5. POST `/api/runs` 携带 `{"input_id":"<新批次 ID>"}` 创建后台执行。
6. GET `/api/runs/{id}` 直到状态为 `succeeded`。08:20 对 8 张出棚单和 8 张回收单发起 8 分区核对，构建预算为 2。复核 12 个候选配对和墙片键的 9 个组合后，把退押建议交核账岗。
7. GET `/api/runs/{id}/export` 下载 JSON。管理员可以从 `/api/audit` 查到创建、排队和完成记录。

```json
{
  "label": "交班验证",
  "data": {
    "partition_count": 8,
    "build_rows": 2,
    "deliveries": [
      {
        "delivery_id": "DLV-WALL-11",
        "hire_tag": "SET-WALL",
        "units": 4
      },
      {
        "delivery_id": "DLV-WALL-12",
        "hire_tag": "SET-WALL",
        "units": 2
      },
      {
        "delivery_id": "DLV-WALL-13",
        "hire_tag": "SET-WALL",
        "units": 6
      },
      {
        "delivery_id": "DLV-RAIL-4",
        "hire_tag": "SET-RAIL",
        "units": 2
      },
      {
        "delivery_id": "DLV-FLAT-1",
        "hire_tag": "SET-FLAT",
        "units": 4
      },
      {
        "delivery_id": "DLV-CASE-8",
        "hire_tag": "SET-CASE",
        "units": 1
      },
      {
        "delivery_id": "DLV-CURTAIN-9",
        "hire_tag": "SET-CURTAIN",
        "units": 4
      },
      {
        "delivery_id": "DLV-UNK-1",
        "hire_tag": null,
        "units": 2
      }
    ],
    "pickups": [
      {
        "pickup_id": "RET-WALL-21",
        "hire_tag": "SET-WALL",
        "units": 3,
        "condition": "ok"
      },
      {
        "pickup_id": "RET-WALL-22",
        "hire_tag": "SET-WALL",
        "units": 4,
        "condition": "ok"
      },
      {
        "pickup_id": "RET-WALL-23",
        "hire_tag": "SET-WALL",
        "units": 5,
        "condition": "ok"
      },
      {
        "pickup_id": "RET-RAIL-7",
        "hire_tag": "SET-RAIL",
        "units": 2,
        "condition": "ok"
      },
      {
        "pickup_id": "RET-FLAT-3",
        "hire_tag": "SET-FLAT",
        "units": 2,
        "condition": "ok"
      },
      {
        "pickup_id": "RET-CASE-7",
        "hire_tag": "SET-CASE",
        "units": 1,
        "condition": "repair"
      },
      {
        "pickup_id": "RET-ORPHAN-3",
        "hire_tag": "SET-CART",
        "units": 1,
        "condition": "ok"
      },
      {
        "pickup_id": "RET-UNK-9",
        "hire_tag": null,
        "units": 2,
        "condition": "discard"
      }
    ]
  }
}
```

## 目录与配置

- `backend/src/domain/` 包含业务规格、输入、样本和机制实现。
- `backend/src/routes/`、`services/`、`repositories/` 对应接口、执行和存取。
- `backend/src/models.py` 定义用户、批次、任务、运行证据与审计表。
- `backend/src/constants.py` 和 OpenAPI 定义角色与运行状态。任务状态依次为 queued、running、succeeded 或 failed。
- `.env.example` 包含回环端口、数据库驱动、Redis 地址、JWT 与 seed 配置。
- 开发时可以用 `docker compose up -d --build backend worker` 单独迭代 Python 服务。BI 或其他下游可读取导出的 JSON。
- 停止并清除本次演示数据使用 `docker compose down -v --remove-orphans`。

## 许可证

本批项目使用 MIT License，见 LICENSE。
