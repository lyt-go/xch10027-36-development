<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>
    <!-- 跨模块数据看板: 仅特定模块展示 -->
    <div v-if="meta.key === 'station_register'" class="dashboard-panel">
      <h3 class="dash-title">海洋监测数据看板</h3>
      <div class="cross-chain-grid">
        <article class="chain-card" v-for="(chain, idx) in stationChains" :key="idx">
          <strong class="chain-label">{{ chain.label }}</strong>
          <span class="chain-value">{{ chain.value }}</span>
          <span class="chain-detail">{{ chain.detail }}</span>
        </article>
      </div>
    </div>
    <!-- 赤潮预警面板 -->
    <div v-if="meta.key === 'red_tide_alert'" class="redtide-panel">
      <h3 class="dash-title">赤潮预警实时状态</h3>
      <div class="redtide-header-bar">
        <div class="risk-badge" :class="redTideRisk">
          <span>总体风险: <strong>{{ redTideRisk === 'high' ? '高' : redTideRisk === 'medium' ? '中' : '低' }}</strong></span>
        </div>
        <span>活跃预警: <strong>{{ redTideData?.active_count ?? 0 }}</strong> / 总数: <strong>{{ redTideData?.total_alerts ?? 0 }}</strong></span>
      </div>
      <div v-if="redTideData?.risk_areas?.length" class="redtide-list">
        <article v-for="(area, idx) in redTideData.risk_areas" :key="idx" class="redtide-card" :class="area.severity === '严重' ? 'severe' : 'warning'">
          <div class="rt-area">
            <strong>{{ area.area }}</strong>
            <span class="rt-severity">{{ area.severity }}</span>
          </div>
          <span>藻种: {{ area.species }} | 密度: {{ area.density }}</span>
          <span>面积: {{ area.area_km2 }} | 持续: {{ area.days }}天</span>
          <span>水质记录: {{ area.quality_records }} | 营养盐: {{ area.nutrient_records }}</span>
        </article>
      </div>
    </div>
    <!-- 站点地图面板 -->
    <div v-if="meta.key === 'station_register'" class="station-map-panel">
      <h3 class="dash-title">监测站点分布地图</h3>
      <div class="station-map-grid">
        <article v-for="station in stationMapData?.stations" :key="station.station_id" class="station-card" :class="station.status === '运行中' ? 'active' : station.status === '已建站' ? 'built' : 'pending'">
          <div class="station-card-head">
            <strong>{{ station.station_name }}</strong>
            <span class="station-status-tag">{{ station.status }}</span>
          </div>
          <span class="station-coords">{{ station.coords || '未设置坐标' }}</span>
          <span>{{ station.sea_area }} | {{ station.station_type }}</span>
          <div class="station-data-grid">
            <span>水质: {{ station.water_quality }}</span>
            <span>营养盐: {{ station.nutrient }}</span>
            <span>海流: {{ station.current }}</span>
            <span>海气: {{ station.meteo }}</span>
            <span>设备: {{ station.equipment }}</span>
            <span>浮游: {{ station.plankton }}</span>
            <span>底栖: {{ station.benthos }}</span>
            <span>沉积: {{ station.sediment }}</span>
          </div>
          <span class="data-complete">数据完备度: {{ station.data_completeness }}</span>
          <span v-if="station.red_tide_risk" class="red-tide-warn">赤潮风险</span>
        </article>
      </div>
    </div>
    <!-- 航次冲突交接视图：窗口、可出航者、另一艘可办窗口与邻站 -->
    <div v-if="meta.key === 'research_voyage'" class="voyage-conflict-panel" data-testid="voyage-conflict-panel">
      <div class="dash-title-row">
        <h3 class="dash-title">航次冲突交接视图</h3>
        <label class="conflict-filter">
          <span>按航次核对</span>
          <input
            v-model="conflictVoyage"
            data-testid="conflict-voyage"
            placeholder="如 voy_v81"
            @change="changeConflictVoyage(conflictVoyage)"
          />
        </label>
        <button class="btn ghost" data-testid="conflict-refresh" type="button" @click="loadConflict">
          刷新交接
        </button>
      </div>
      <p class="conflict-hint">
        窗口按实际站号和起止时间分别确认；同名站属另一海域时使用不同站号，不因此被锁。
        同一站的重叠时段只支持一份有效出航凭据。
      </p>
      <div v-if="voyageConflict" class="conflict-summary">
        <span v-for="(value, label) in voyageConflict.summary" :key="String(label)">
          {{ label }}：<strong>{{ value }}</strong>
        </span>
      </div>
      <div v-if="voyageConflict?.items?.length" class="conflict-grid">
        <article
          v-for="group in voyageConflict.items"
          :key="group['站点编号'] + group['窗口开始时间']"
          class="conflict-card"
          :class="group.冲突 ? 'conflict' : 'clear'"
          :data-testid="`window-${group['站点编号']}`"
        >
          <div class="conflict-card-head">
            <strong>{{ group['站点名称'] || group['站点编号'] }}</strong>
            <span class="conflict-tag">{{ group.冲突 ? '出航冲突' : '窗口单一' }}</span>
          </div>
          <span class="conflict-meta">
            实际站号 {{ group['站点编号'] }} · {{ group['调查海域'] }} · 窗口 {{ group['窗口'] }}
          </span>
          <span v-if="group['可出航者']" class="conflict-ok" data-testid="departure-eligible">
            可出航：{{ group['可出航者']['航次编号'] }}（{{ group['可出航者']['船舶名称'] || '未指定船舶' }}）
            · 凭据 {{ group['可出航者']['窗口凭据'] || '待签发' }}（{{ group['可出航者']['凭据状态'] }}）
          </span>
          <span v-else class="conflict-blocked">当前该窗口没有可出航凭据</span>
          <div v-if="group.受阻船舶?.length" class="conflict-alt">
            <span
              v-for="alt in group.受阻船舶"
              :key="alt['航次编号']"
              data-testid="conflict-alternative"
            >
              受阻：{{ alt['航次编号'] }}（{{ alt['船舶名称'] || '未指定' }}）— {{ alt['原因'] }}
              <template v-if="alt['可出航窗口']">；可办窗口 {{ alt['可出航窗口'] }}</template>
            </span>
          </div>
          <div v-if="group.邻站?.length" class="conflict-neighbors">
            <span v-for="station in group.邻站" :key="station['站点编号']">
              邻站 {{ station['站点编号'] }}（{{ station['站点名称'] }}）:
              {{ station['可出航窗口'] || '暂无窗口' }} · {{ station['说明'] }}
            </span>
          </div>
          <div class="conflict-rows">
            <span v-for="row in group.航次" :key="row.id" :data-testid="`conflict-row-${row['航次编号']}`">
              {{ row['航次编号'] }} / {{ row['船舶名称'] || '未指定' }} / {{ row['status'] }}
              / {{ row['凭据状态'] || '未签发' }} — {{ row['出航资格'] }}
              <template v-if="row['失效原因']">（原预约失效：{{ row['失效原因'] }}）</template>
            </span>
          </div>
        </article>
      </div>
      <p v-else class="empty-state">暂无需要交接的航次窗口</p>
      <div v-if="voyageConflict?.dispatches?.length" class="conflict-dispatch">
        <h4>站点调度接办</h4>
        <article v-for="item in voyageConflict.dispatches" :key="item.id" data-testid="dispatch-item">
          <span>
            {{ item['调度编号'] }} · 站 {{ item['站点编号'] }} · {{ item['窗口开始时间'] }}–{{ item['窗口结束时间'] }}
            · 原航次 {{ item['航次编号'] }}（{{ item['船舶名称'] || '未指定' }}）
            · {{ item['接办状态'] }}
            <template v-if="item['接办航次']"> → {{ item['接办航次'] }}</template>
          </span>
          <button
            v-if="item['接办状态'] === '待接办'"
            class="link"
            type="button"
            :data-testid="`dispatch-accept-${item.id}`"
            @click="acceptPendingDispatch(item.id, conflictVoyage)"
          >
            接办窗口
          </button>
        </article>
      </div>
      <div v-if="voyageConflict?.events?.length" class="conflict-events">
        <h4>交接记录（领取／通知／回执／延迟／改派）</h4>
        <ul>
          <li v-for="event in voyageConflict.events" :key="event.id" :data-testid="`event-${event['事件类型']}`">
            <strong>{{ event['事件类型'] }}</strong>
            · {{ event['航次编号'] }}（{{ event['船舶名称'] || '未指定' }}）
            · {{ event['窗口'] || event['站点编号'] }} · {{ event['时间'] }}
            <span class="event-detail">{{ event['说明'] }}</span>
          </li>
        </ul>
      </div>
    </div>
    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>
    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>
    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form><div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块链接</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            {{ row.status }}
            <span
              v-if="meta.key === 'research_voyage'"
              class="eligibility"
              :class="row['_可出航'] ? 'ok' : 'blocked'"
              :data-testid="`eligibility-${row['航次编号']}`"
            >{{ row['_出航资格'] }}</span>
          </td>
          <td class="cross-links-cell"><span class="cross-link-tag" v-for="(link, lk) in extractCrossLinks(row)" :key="String(lk)">{{ link }}</span></td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              :title="action === '确认出航' ? String(row['_出航资格'] ?? '') : undefined"
              @click="handleAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { useWorkbench } from '@/composables/useWorkbench'

const props = defineProps<{ moduleKey: string }>()

const {
  meta,
  rows,
  total,
  errorMessage,
  filters,
  filterFields,
  showCreate,
  creating,
  createValues,
  stationMapData,
  redTideData,
  redTideRisk,
  stats,
  stationChains,
  statusSummary,
  extractCrossLinks,
  resetFilters,
  exportRows,
  openCreate,
  submitCreate,
  runAction,
  reload,
  reassign,
  voyageConflict,
  conflictVoyage,
  loadConflict,
  changeConflictVoyage,
  acceptPendingDispatch,
} = useWorkbench(props.moduleKey)

// 确认出航 / 提交延迟需要船长补充说明：延迟原因会进入交接记录，
// 也是受影响船长查询原预约为何失效的依据。
function handleAction(action: string, row: import('@/data/types').EntryRow) {
  if (action === '提交延迟') {
    const reason = window.prompt('提交延迟的原因（接班人据此改派与查询原预约失效原因）', '上一组复测延迟')
    if (reason === null) return
    void runAction(action, row, reason || '上一组复测延迟')
    return
  }
  if (action === '释放窗口') {
    const reason = window.prompt('释放窗口的说明', '主动释放出航窗口')
    if (reason === null) return
    void runAction(action, row, reason || '主动释放出航窗口')
    return
  }
  if (action === '改派航次') {
    const target = window.prompt('改派给哪个航次（接班人已排好的航次编号）', 'voy_v82')
    if (target === null) return
    const ship = window.prompt('接管船舶名称', '科学2号')
    if (ship === null) return
    const start = window.prompt('接续窗口开始时间（留空沿用原窗口）', '') ?? ''
    const end = window.prompt('接续窗口结束时间（留空沿用原窗口）', '') ?? ''
    void reassign(row, {
      voyage_number: target,
      ship_name: ship,
      station_code: String(row['站点编号'] ?? ''),
      window_start: start,
      window_end: end,
      remark: '接班人改派',
    })
    return
  }
  void runAction(action, row)
}
</script>

<style scoped>
.voyage-conflict-panel {
  background: #f7fbf4;
  border: 1px solid #cfdbd5;
  border-left: 4px solid #175849;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.dash-title-row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.dash-title-row .dash-title { margin: 0; border: none; padding: 0; flex: 1; }
.conflict-filter { display: flex; gap: 6px; align-items: center; font-size: 12px; color: #50665e; }
.conflict-filter input { border: 1px solid #cfdbd5; border-radius: 6px; padding: 5px 8px; font-size: 13px; }
.conflict-hint { font-size: 12px; color: #50665e; margin: 8px 0; }
.conflict-summary { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; margin-bottom: 10px; }
.conflict-summary strong { font-size: 15px; color: #175849; }
.conflict-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 10px; }
.conflict-card { background: #fff; border: 1px solid #cfdbd5; border-left: 4px solid #22a06b; border-radius: 6px; padding: 10px 12px; font-size: 12px; display: flex; flex-direction: column; gap: 5px; }
.conflict-card.conflict { border-left-color: #d97706; background: #fffdf5; }
.conflict-card-head { display: flex; justify-content: space-between; align-items: center; }
.conflict-tag { font-size: 11px; padding: 1px 7px; border-radius: 3px; background: #e7f5ec; color: #14663f; }
.conflict.conflict-tag, .conflict .conflict-tag { background: #fdf0d5; color: #9a5b00; }
.conflict-meta { color: #50665e; }
.conflict-ok { color: #14663f; font-weight: 600; }
.conflict-blocked { color: #9a5b00; font-weight: 600; }
.conflict-alt span, .conflict-neighbors span, .conflict-rows span { display: block; padding: 2px 0; border-top: 1px dashed #e2e8e4; color: #33463d; }
.conflict-dispatch, .conflict-events { margin-top: 12px; font-size: 12px; }
.conflict-dispatch article { display: flex; justify-content: space-between; gap: 10px; padding: 6px 0; border-top: 1px dashed #cfdbd5; }
.conflict-events li { margin: 3px 0; }
.event-detail { color: #50665e; }
.eligibility { display: block; font-size: 11px; margin-top: 2px; }
.eligibility.ok { color: #14663f; }
.eligibility.blocked { color: #9a5b00; }
.dashboard-panel,
.redtide-panel,
.station-map-panel {
  background: linear-gradient(135deg, #e8f4fd 0%, #f0f8ff 100%);
  border: 1px solid #bdd7ee;
  border-radius: 8px;
  padding: 16px;
  margin-bottom: 16px;
}
.dash-title {
  margin: 0 0 12px;
  font-size: 15px;
  color: #1a5276;
  border-bottom: 2px solid #3498db;
  padding-bottom: 6px;
}
.cross-chain-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
}
.chain-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px 12px;
  border-left: 3px solid #3498db;
}
.chain-label {
  font-size: 13px;
  color: #555;
}
.chain-value {
  display: block;
  font-size: 20px;
  font-weight: 700;
  color: #1a5276;
  margin: 4px 0;
}
.chain-detail {
  font-size: 11px;
  color: #888;
}
.redtide-header-bar {
  display: flex;
  gap: 16px;
  margin-bottom: 10px;
  align-items: center;
}
.risk-badge {
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
}
.risk-badge.high { background: #fde8e8; color: #c0392b; border: 1px solid #e74c3c; }
.risk-badge.medium { background: #fef5e7; color: #e67e22; border: 1px solid #f39c12; }
.risk-badge.low { background: #e8f8f0; color: #27ae60; border: 1px solid #2ecc71; }
.redtide-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
}
.redtide-card {
  background: #fff;
  border-radius: 5px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.redtide-card.severe { border-left: 3px solid #e74c3c; }
.redtide-card.warning { border-left: 3px solid #f39c12; }
.rt-area { display: flex; justify-content: space-between; }
.rt-severity { font-size: 11px; padding: 1px 6px; border-radius: 3px; }
.severe .rt-severity { background: #fde8e8; color: #c0392b; }
.warning .rt-severity { background: #fef5e7; color: #e67e22; }
.station-map-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}
.station-card {
  background: #fff;
  border-radius: 6px;
  padding: 10px;
  font-size: 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.station-card.active { border-left: 3px solid #27ae60; }
.station-card.built { border-left: 3px solid #3498db; }
.station-card.pending { border-left: 3px solid #95a5a6; }
.station-card-head { display: flex; justify-content: space-between; align-items: center; }
.station-status-tag {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
}
.active .station-status-tag { background: #e8f8f0; color: #27ae60; }
.built .station-status-tag { background: #e8f4fd; color: #3498db; }
.pending .station-status-tag { background: #f5f5f5; color: #7f8c8d; }
.station-coords { color: #888; font-size: 11px; }
.station-data-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 2px 6px;
  font-size: 10px;
  color: #666;
}
.data-complete { color: #3498db; font-weight: 600; font-size: 11px; }
.red-tide-warn {
  background: #fde8e8;
  color: #c0392b;
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 10px;
  display: inline-block;
  width: fit-content;
}
.cross-link-tag {
  display: inline-block;
  background: #e8f4fd;
  color: #2980b9;
  font-size: 10px;
  padding: 1px 5px;
  margin: 1px 2px;
  border-radius: 3px;
  white-space: nowrap;
}
.cross-links-cell {
  max-width: 180px;
  overflow: hidden;
}
.cross-links-cell .cross-link-tag {
  display: block;
  margin: 1px 0;
}
</style>