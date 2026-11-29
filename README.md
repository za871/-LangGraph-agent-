# 基于 LangGraph 的旅游规划工作流

当前实现：**Coordinator 协调器 + Planner 规划器 + Executor 执行器 + Reporter 播报器**。结构对齐 `E:\aiwen\day08` 的模板：
协调器做意图判断和请求校验，规划器决定查什么，Executor 按计划直接执行查询，Reporter 汇总结果并生成用户回复。

```text
用户输入
  → coordinator    判断意图，抽取目的地/出发地/交通偏好
  → TravelRequest  pydantic 校验；失败则用模型 reply 追问
  → planner        决定景点/餐饮/住宿/路线/推荐查询，或追问
  → executor       按 action 直接执行查询（每步一次），写入 tool_results
  → reporter       汇总结果、按状态与错误类别播报、输出 final_report
```

## Coordinator

模型输出 `TravelCoordination`（本轮条件补丁）：

| 字段 | 含义 |
| --- | --- |
| `intent` | `trip_plan` / `transport` / `destination_info` / `recommend_attractions` / `chitchat` / `other` |
| `destination` | 目的地条件（`ConstraintValue`） |
| `origin` | 出发地条件 |
| `transport_preference` | 交通偏好条件列表，值为 `train` / `flight` / `bus` / `car` |
| `start_date` / `end_date` | 日期条件，标准值为 `YYYY-MM-DD` |
| `duration_days` | 天数条件 |
| `budget` | 预算金额条件 |
| `reply` | 缺项追问或闲聊回应 |
| `reset` | 用户开始全新行程时置 `true` |

每个条件是 `ConstraintValue`：

| 字段 | 含义 |
| --- | --- |
| `value` | 解析后的值；没有则为 `null` |
| `source` | `user_explicit` / `model_inferred` / `none` |
| `confirmation` | `confirmed` / `unconfirmed` / `missing` |
| `original_text` | 用户原话片段，例如“清明节去” |

校验模型 `TravelRequest` 保存合并后的同一组结构化条件：

- `destination` 必须有值；
- `trip_plan`、`transport` 还要求 `origin` 有值；
- 出发地和目的地相同则抛 `ValidationError`；
- `destination_info`、`recommend_attractions` 允许没有 `origin`；
- 日期、天数、预算可以为空，由 Planner 按意图决定是否追问。

Coordinator 负责调用模型、把本轮补丁合并进已知条件、构造 `TravelRequest`。合并规则：

- 用户明确值（`user_explicit`）覆盖旧值并保持 `confirmed`；
- 模型推断值（`model_inferred`）只补空缺项，保持 `unconfirmed`，不能覆盖已有值；
- 本轮没提到的字段原样保留；
- `reset=true` 时先清空上一行程，再写入本轮新值；
- 值留空时统一归一为 `source=none`、`confirmation=missing`。

## Planner

输入用户原话和合并后的结构化 `travel_request`，输出 1–4 个计划步骤：

| action | 用途 |
| --- | --- |
| `search_attractions` | 搜索目的地景点 |
| `search_dining` | 搜索目的地餐饮 |
| `search_accommodations` | 搜索目的地住宿 |
| `search_route` | 查询出发地到目的地的交通方式、耗时、班次 |
| `recommend_places` | 按推荐度取目的地排名前 5 的景点，与普通景点搜索区分 |
| `ask_user` | 缺少必要条件或条件未确认，只输出一条追问 |

只有 `confirmation="confirmed"` 且 `value` 非空的条件才能用于计划。规则：

- Planner 只生成查询步骤，不调用工具、不处理重试；每条查询由 Executor 执行一次；
- 按用户提到的类别分别生成步骤：只说住宿就只安排 `search_accommodations`；“杭州景点美食住宿”拆成景点、餐饮、住宿三条搜索；
- `trip_plan`：检查 `destination`、`origin`、`start_date`、`duration_days`、`budget`；条件齐全时安排 `search_route` 和用户提到的类别搜索，缺少或未确认的字段只生成针对缺项的追问；
- `transport`：检查 `origin`、`destination`、`transport_preference`，只安排 `search_route`；
- `destination_info`：只安排用户提到的类别搜索；
- `recommend_attractions`：只安排一条 `recommend_places`，不因缺天数/预算追问；
- `ask_user` 必须独占整个计划，`question` 不能为空；
- `query` 只是可选的偏好描述，出发地、目的地、交通方式等参数由 Executor 从 `travel_request` 组装；
- `uses` 记录依赖的已确认条件字段，例如 `["origin", "destination"]`；Executor 执行前会校验，未确认时不调用查询；
- 计划在执行前会经过 `TravelPlan` 校验，无效计划直接返回“计划无效：…”而不会进入 Executor。

## Executor

按 `plan.steps` 顺序查固定动作表 `ACTION_HANDLERS`，每个步骤只调用一次对应函数。没有节点内 ReAct，没有模型临时生成工具参数，也没有失败后的兜底重查。

| Plan action | 固定处理函数 | 参数来源 | `ToolResult.tool` |
| --- | --- | --- | --- |
| `search_route` | `run_route` | `origin`、`destination`、`transport_preference` | `search_route` |
| `search_attractions` | `run_attractions` | `destination` + 可选 query | `search_attractions` |
| `search_dining` | `run_dining` | `destination` + 可选 query | `search_dining` |
| `search_accommodations` | `run_accommodations` | `destination` + 可选 query | `search_accommodations` |
| `recommend_places` | `run_recommendation` | `destination` | `recommend_places` |

每个处理函数按固定顺序执行：参数校验 → 组装参数 → 单次工具调用 → 结果封装。三类搜索每步独立执行、独立记录：某一类失败只影响自己，不影响其他类别。

错误在 Executor 内统一分类：

| 情况 | status | error.code | retryable |
| --- | --- | --- | --- |
| 查到结果 | `ok` | – | false |
| 正常完成但没有匹配 | `empty` | – | false |
| 缺少必要参数 | `error` | `missing_parameter` | false |
| 参数不合法 | `error` | `parameter_error` | false |
| 交通方式暂不支持 | `error` | `unsupported_mode` | false |
| 接口超时、临时故障 | `error` | `provider_error` | true |
| 未配置密钥等系统问题 | `error` | `internal_error` | false |

缺少参数或交通方式不支持时不会调用查询服务；`retryable=true` 只用于播报建议，本次执行不会自动重试。交通偏好映射：`car` → `driving`，`bus` → `bus`；`train` / `flight` 写入 `unsupported_mode`。

## Reporter

输入 `question`、`travel_request`、`plan` 和 `tool_results`，输出 `final_report`。

`tool_results` 每项是 `ToolResult`：

| 字段 | 含义 |
| --- | --- |
| `tool` | `search_attractions`、`search_dining`、`search_accommodations`、`search_route` 或 `recommend_places` |
| `status` | `ok` / `empty` / `error` |
| `query` | 本次查询内容 |
| `result` | 成功或空结果时的结构化数据；失败时为 `null` |
| `error` | 失败时为 `{code, message}`，code 是 `missing_parameter` / `parameter_error` / `unsupported_mode` / `provider_error` / `internal_error` |
| `retryable` | 是否适合稍后重试；参数错误为 `false` |

Reporter 会让模型只依据这些结果写正文，并在末尾追加固定的查询状态：

```text
查询状态：
- 景点「杭州」：成功
- 餐饮「杭州」：无结果
- 住宿「杭州」：失败（provider_error：高德接口错误，可稍后重试）
- 路线「上海→杭州」：成功
```

播报规则：`empty` 说明没查到并建议换关键词、扩大区域或更换类别；`missing_parameter` 请用户补充缺失条件；`unsupported_mode` 说明交通方式暂不支持并建议自驾或大巴；`parameter_error` 请用户修正条件；`provider_error` / `internal_error` 说明服务暂时不可用，只有 `retryable=true` 才建议稍后再试。以上错误都不建议重试原请求，除非明确 `retryable=true`。某一类别失败时仍然播报其他类别，不推断错误原因，也不把“无结果”说成“查询失败”。

## 地点查询工具

`app/tools/place.py` 用 Tavily 搜索把城市或景点名称转成标准名称和地址：

```text
输入：地点名称
  → Tavily 搜索 "{name} 地址"
  → PlaceInfo { name, address, source }
```

```powershell
py -3.12 -m app.tools place "西湖"
```

```json
{
  "name": "西湖",
  "address": "浙江省杭州市西湖区",
  "source": "https://baike.baidu.com/item/西湖"
}
```

Tavily 只返回网页结果，地址从结果摘要中解析；找不到时返回 `null`，不编造。

## 分类搜索工具

`app/tools/poi.py` 用高德 POI 分类检索，类别映射集中配置，统一返回 `{city, items}`：

| 函数 | 高德类型 | 条目字段 |
| --- | --- | --- |
| `search_attractions(city, keyword=None, limit=10)` | `110000` 风景名胜 | `name`、`address`、`category`、`rating` |
| `search_dining(city, keyword=None, limit=10)` | `050000` 餐饮服务 | `name`、`address`、`cuisine`、`rating`、`price_level` |
| `search_accommodations(city, keyword=None, limit=10)` | `100000` 住宿服务 | `name`、`address`、`accommodation_type`、`rating`、`price_level` |

```powershell
py -3.12 -m app.tools dining "杭州" "本帮菜" --limit 5
```

```json
{
  "city": "杭州",
  "items": [
    {
      "name": "楼外楼",
      "address": "孤山路30号",
      "cuisine": "本帮江浙菜",
      "rating": 4.6,
      "price_level": "人均150元"
    }
  ]
}
```

类别码和过滤词集中在 `POI_CATEGORIES`，提示词里不写类别；结果按类型前缀过滤、按名称去重并按高德综合排序截取。评分和价格只在数据源实际返回时填写。`recommend_places` 仍负责“按推荐度排序的景点”，与普通景点搜索分离；`lookup_place` 只提供命令行地点查询，不再作为计划动作。

## 路线查询工具

`app/tools/route.py` 用高德 Web 服务把起点、终点和出行方式转成路线信息：

```text
输入：起点、终点、出行方式
  → 高德地理编码（地点名 → 经度,纬度；查不到再走 POI 搜索）
  → 高德路径规划
  → RouteInfo { origin, destination, mode, distance_m, duration_s, summary }
```

```powershell
py -3.12 -m app.tools route "上海" "杭州" driving
```

```json
{
  "origin": "上海",
  "destination": "杭州",
  "mode": "driving",
  "distance_m": 180000,
  "duration_s": 7200,
  "summary": "途经沪昆高速、环城北路"
}
```

支持 `driving` / `bus`。两者都走高德驾车路径：`driving` 返回耗时，`bus` 只取公路里程、`duration_s` 为 `null`。起点和终点可以直接写 `经度,纬度` 跳过地理编码。`distance_m` 单位为米，`duration_s` 单位为秒。

## 景点推荐工具

`app/tools/recommend.py` 用高德 POI 找候选，再用 Tavily 摘要补介绍：

```text
输入：城市
  → 高德 place/text（keywords=景点，types=110000，sortrule=weight）
  → 过滤停车场/售票处，按名称去重
  → 推荐分 = 高德评分 + 5A/4A 加成，取前 5
  → Tavily 逐条抓介绍（失败留空）
  → list[Attraction] { name, address, rating, level, ticket, intro, source, score }
```

高德没有公开评论数，`score` 只表示“评分 + 景区等级加成”，不是全网热度；同分时保持高德综合排序。介绍来自网页摘要截断，拿不到就留空，Reporter 不会补写。`TAVILY_API_KEY` 未配置时只返回景点列表，不影响排序。

## 目录

```text
app/
├─ schema.py               TravelCoordination、ConstraintValue、TravelRequest、TravelPlan、Attraction、ToolError、ToolResult、TravelState
├─ constraints.py          行程条件读写与多轮合并规则
├─ llm.py                  OpenAI 兼容模型工厂
├─ tools/                 外部工具包，按依赖拆分
│  ├─ __init__.py         公开 API 汇总
│  ├─ __main__.py         python -m app.tools 入口
│  ├─ cli.py              命令行参数解析
│  ├─ place.py            Tavily 地点查询
│  ├─ route.py            高德路线查询
│  ├─ poi.py              高德 POI 分类搜索
│  ├─ recommend.py        高德 POI + Tavily 景点推荐
│  ├─ amap.py             高德 HTTP 客户端
│  ├─ tavily.py           Tavily 客户端
│  └─ _common.py          共享常量与字段读取助手
├─ prompts/
│  ├─ coordinator.md       Coordinator 提示词
│  ├─ planner.md           Planner 提示词
│  └─ reporter.md          Reporter 提示词
├─ graph/
│  ├─ build_graph.py       主图装配
│  └─ nodes/
│     ├─ coordinator.py
│     ├─ planner.py
│     ├─ executor.py        按 action 直接分派查询，统一 ToolResult
│     └─ reporter.py
├─ api.py                  FastAPI 本地演示桥接（复用 build_graph，托管前端）
└─ preview.py              命令行演示
web/
└─ index.html              单页前端：多轮对话、条件面板、计划与查询状态
tests/
├─ conftest.py             共享模型/工具替身与测试辅助
├─ test_schema.py          契约与计划/结果校验
├─ test_constraints.py     条件来源、确认状态与多轮合并
├─ test_coordinator.py     协调器与追问
├─ test_planner.py         规划器与无效计划
├─ test_executor.py        动作分派、uses 校验、错误分类
├─ test_reporter.py        播报与查询状态
├─ test_tools.py           地点、路线、推荐、分类搜索
├─ test_graph.py           主图与多轮状态
└─ test_api.py             Web 接口、多轮上下文与密钥脱敏
```

## 运行

先配置模型和工具密钥（也可以写在项目根目录 `.env`）：

```powershell
$env:OPENAI_API_KEY="..."
$env:OPENAI_MODEL="..."
$env:OPENAI_BASE_URL="..."   # 可选
$env:TAVILY_API_KEY="..."
$env:AMAP_API_KEY="..."
```

然后运行：

```powershell
py -3.12 app\preview.py "从上海去杭州玩三天，想坐高铁"
py -3.12 app\preview.py            # 交互式多轮，同一 thread 保留上下文
py -3.12 -m pytest -q              # 运行测试
```

`preview.py` 输出最终回复；需要追问时输出追问话术，直接继续输入即可补条件。

## Web 演示界面

`app/api.py` 是一个只用于本地演示的 FastAPI 桥接层，`web/index.html` 是配套的单页前端（原生 HTML/CSS/JS，无构建步骤）。它复用同一个 `build_graph()`，所以多轮条件、计划、查询状态和错误分类与 CLI 一致；没有数据库、账号或部署配置。

```powershell
py -3.12 -m uvicorn app.api:app --port 8000
# 浏览器打开 http://127.0.0.1:8000
```

| 接口 | 说明 |
| --- | --- |
| `GET /api/health` | 返回 `{ready, missing}`；缺少模型配置时前端直接提示 |
| `POST /api/chat` | 入参 `{message, thread_id}`；返回 `kind`、`travel_request`、`plan`、`tool_results`、`final_report` |

`kind` 取值：`report`（有查询结果）、`ask_user`（计划只有追问）、`message`（闲聊或条件校验兜底）。前端按 `source` / `confirmation` 展示“已确认 / 待确认”条件，并列出计划步骤、查询状态和错误类别；同一 `thread_id` 会沿用上一轮条件，“新行程”按钮换成新的 `thread_id`。

> 说明：PRD 的非目标原本排除了网页入口，这个桥接层只为毕设演示服务，不改变 CLI、图结构或工具实现。不需要界面时，删除 `app/api.py`、`web/` 和 `tests/test_api.py` 即可回到纯 CLI 形态。

## 多轮会话

`build_graph()` 默认带 `MemorySaver`，同一 `thread_id` 会保留上一轮的 `travel_request`：

```python
graph = build_graph(create_model())
config = {"configurable": {"thread_id": "demo"}}

# 第一轮
graph.invoke(initial_state("从上海去杭州玩"), config)

# 第二轮只补充“三天”，Coordinator 会沿用上一轮的城市
graph.invoke({"question": "三天", "messages": [HumanMessage(content="三天")]}, config)
```

`initial_state()` 只用于第一轮；后续轮次只传 `question` 和新增的 `messages`，不要把 `travel_request=None` 重新写回状态。`TravelCoordination.reset=true` 用于开始一个全新行程。

每轮 Coordinator 只输出条件补丁，`constraints.merge_request()` 负责合并：明确值覆盖、推断值只补空缺、未提及字段保留、`reset` 清空旧行程。`travel_request` 因此始终保存完整的结构化条件，而不是靠对话记录临时推断。

## 接入方式

```python
from langchain_core.messages import HumanMessage

from app.graph import build_graph
from app.llm import create_model
from app.schema import initial_state

graph = build_graph(create_model())
result = graph.invoke(
    initial_state("从上海去杭州玩三天，想坐高铁"),
    {"configurable": {"thread_id": "demo"}},
)
print(result["travel_request"])
print(result["final_report"])
```

自定义模型对象只需实现：

```python
coordinate(text, known) -> TravelCoordination
plan(context) -> TravelPlan
report(context) -> str
```

## 下一步

- `confirm` / `finalize`：确认后输出最终方案；
- 需要持久化多轮状态时，把 `build_graph(checkpointer=...)` 换成 Sqlite/Redis checkpointer。
