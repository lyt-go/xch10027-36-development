# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期、实际站号、出航窗口、窗口凭据 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数 |
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 调查航次：出航窗口凭据与冲突交接

出航确认不是普通的状态推进：船长必须先取得该站出航窗口的凭据。

- 窗口按 **实际站点编号 + 起止时间** 判定。同名站若属于另一片海域，使用不同站号，
  不会互相锁住。
- 同一站点的重叠时段只允许 **一份** 有效出航凭据（`待回执` / `已回执`）。
  其余航次在视图里显示为受阻，并给出同站下一档或邻站可办窗口。
- 工作视图（列表 `_可出航` / `_出航资格`）与真正的 `确认出航` 动作使用同一套判定，
  不会出现视图说能走、动作却失败的情况。
- 延迟、改派、释放窗口都会把原凭据标记为失效，并在 `voyage_event` 里保留
  领取、通知、回执、延迟、改派、失效的完整轨迹；受影响船长可按航次找回。
- 站点调度在 `station_dispatch` 里接手未落定的窗口（凭据已签发、回执未到等）。

### 接口

| 接口 | 说明 |
| --- | --- |
| `GET /api/research_voyage/conflict[?voyage_number=&station_code=]` | 冲突交接视图：窗口、可出航者、受阻船舶、另一艘可办窗口、邻站、事件、调度单 |
| `GET /api/voyage-conflict` | 同上（兼容入口） |
| `GET /api/research_voyage/events[?voyage_number=]` | 领取／通知／回执／延迟／改派／失效记录 |
| `GET /api/research_voyage/windows[?station_code=]` | 站点取样窗口表 |
| `GET /api/research_voyage/dispatch[?voyage_number=]` | 站点调度接办记录 |
| `POST /api/research_voyage/{id}/reassign` | 改派：`voyage_number`、`ship_name`、`station_code`、`window_start`、`window_end`、`remark` |
| `POST /api/research_voyage/dispatch/{dispatch_id}/accept` | 调度从出航窗口凭据接办未落定窗口 |

航次动作新增：`确认出航`（签发窗口凭据）、`登记回执`、`提交延迟`、`释放窗口`、
`改派航次`。`开始执行` 要求已有有效出航窗口凭据。
