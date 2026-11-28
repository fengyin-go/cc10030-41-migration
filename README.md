# 航次编排协作台

航运调度员、船长和港口代理共同编排航线、分配船舶、登记货物并跟踪每个航次的装载与到港状态。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 船舶档案 | `vessel` | 船舶 | 船名、总吨位、载重吨 |
| 航线编排 | `route` | 航线 | 起运港、目的港、经停港口 |
| 航次编排 | `voyage` | 航次 | 船舶编号、航线编号、计划离港 |
| 货物登记 | `cargo` | 货物 | 货物品名、托运方、件数 |
| 船员排班 | `crew_shift` | 排班单 | 船员姓名、岗位、上船日期 |
| 燃料记录 | `fuel_log` | 燃料记录 | 船舶编号、加油港口、燃料类型 |
| 港口挂靠 | `port_call` | 挂靠记录 | 航次编号、挂靠港口、预计到港 |
| 箱号登记 | `container` | 集装箱 | 箱号、箱型尺寸、封条编号 |
| 气象预警 | `weather_alert` | 预警通知 | 预警海域、预警类型、预警等级 |
| 事故记录 | `accident_log` | 事故记录 | 发生时间、发生海域、涉事船舶 |
| 船舶检验 | `inspection` | 检验记录 | 船舶编号、检验类型、检验机构 |
| 通关申报 | `clearance` | 申报单 | 航次编号、申报类型、申报港口 |
| 租船合约 | `charter` | 合约单 | 租用船舶、承租方、日租金 |
| 泊位安排 | `berth` | 泊位安排 | 港口名称、泊位编号、靠泊船舶 |
| 舱单编制 | `manifest` | 舱单 | 航次编号、货物清单、托运方汇总 |
| 航海日志 | `voyage_log` | 日志条目 | 航次编号、记录时刻、船位经纬度 |
| 船舶保养 | `maintenance` | 保养记录 | 船舶编号、保养项目、保养周期 |
| 船员证书 | `crew_cert` | 证书记录 | 船员姓名、证书类型、证书编号 |
| 调度指令 | `dispatch_note` | 指令单 | 接收船舶、指令内容、发出时间 |
| 费率核算 | `tariff` | 费率单 | 服务项目、计费单位、标准费率 |

## 通关申报审核协议（旧页兼容 / 新版办理单）

旧页面提交的是动作「审核申报」，不带挂靠编号；新版办理单明确指定已确认的
**挂靠编号**。两版共用同一张「港次审核结果」表，同一次审核不会由新旧两页分别生效。

| 用途 | 入口 |
| --- | --- |
| 当前协议与回滚说明 | `GET /api/clearance/protocol` |
| 旧页面审核申报（兼容） | `POST /api/clearance/{id}/actions` `{"action":"审核申报"}` |
| 新版办理单（指定挂靠） | `POST /api/clearance/{id}/audit` `{"挂靠编号": 3}` |
| 按原申报单号查结果 | `GET /api/clearance/{id}/audit-result` |
| 按挂靠编号查结果 | `GET /api/port_call/{id}/audit-result` |
| 港口挂靠放行 | `POST /api/port_call/{id}/release` |
| 港次审核结果列表 | `GET /api/clearance/audit-results` |

规则：

- 旧请求只在同航次、同申报港口下恰好一条「已确认」挂靠时可唯一识别并生效；
  多条挂靠时旧请求不生效，需在新版办理单指定挂靠编号。
- 同一张申报单已有生效中的港次审核结果时，换挂靠或换入口重提一律返回
  `CONFLICT`，并携带已办的办理单号和挂靠编号；一条挂靠也只能对应一条结果。
- 港口放行只消费指向该挂靠编号的港次审核结果；放行前 `audit-result`
  会提示同港哪次挂靠已办。结果状态为 已签发 → 已消费。
- 退回补充/标记失效会撤销尚未消费的结果并释放同一次业务。

回滚：把环境变量 `AUDIT_PROTOCOL` 设为 `v1`（或 `legacy`/`rollback`）即回到
兼容入口；旧入口与结果查询在两种模式下都可用，已签发的港次审核结果仍可按
原申报单号查询。新版入口在回滚模式下返回 `PROTOCOL_ROLLED_BACK` 及结果包。

```bash
# 回滚部署
AUDIT_PROTOCOL=v1 ./run.sh
# 新版部署（默认）
./run.sh
```

前端在「通关申报」与「港口挂靠」两个工作台页面提供协议面板：前者可在同一处
用旧页/新页两版入口办理并按申报单号复查；后者放行前核对哪次挂靠已办。

### 测试

```bash
cd backend && python3 -m pytest -q      # 领域规则、协议迁移、冲突与放行、HTTP 端到端
cd frontend && npm test                 # 审核协议领域逻辑与两个协议面板
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

领域：应用开发
子方向：web前端/全栈开发
