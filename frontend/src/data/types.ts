/** 海洋监测数据看板、赤潮预警、站点地图等前端组件的类型定义 */
export type DashboardData = {
  system: string
  version: string
  modules: number
  stations: number
  active_stations: number
  total_records: number
  red_tide_active: number
  deployed_equipment: number
  published_assessments: number
  active_voyages: number
  data_chains: Record<string, boolean>
  generated_at: string
}

export type StationMapData = {
  stations: StationMapItem[]
  total: number
}

export type StationMapItem = {
  station_id: number
  station_name: string
  station_code: string
  sea_area: string
  coords: string
  station_type: string
  status: string
  water_quality: number
  nutrient: number
  current: number
  meteo: number
  equipment: number
  plankton: number
  benthos: number
  sediment: number
  red_tide_risk: boolean
  data_completeness: string
}

export type RedTidePanelData = {
  active_count: number
  total_alerts: number
  risk_areas: RedTideArea[]
  overall_risk: string
}

export type RedTideArea = {
  area: string
  species: string
  density: string
  area_km2: string
  days: string
  quality_records: number
  nutrient_records: number
  severity: string
}

export type ChainData = {
  station: string
  quality_records: number
  nutrient_records: number
  red_tide_alerts: number
  risk_level: string
}

export type BioChainData = {
  area: string
  plankton: number
  benthos: number
  sediment: number
  biodiversity: number
  assessment: number
  avg_shannon: number
  health: string
}

export type HealthIndex = {
  station: string
  total_score: number
  grade: string
  breakdown: {
    water_quality: number
    nutrient: number
    biology: number
    pollution: number
  }
  data_records: number
}

export type OutlierData = {
  total_abnormal: number
  total_pending: number
  module_details: Record<string, {
    total: number
    abnormal: number
    pending: number
    anomaly_rate: string
  }>
  system_status: string
}

export type BiodiversityHotspot = {
  area: string
  shannon: number
  simpson: number
  species_count: number
  status: string
  plankton_records: number
  benthos_records: number
  health_score: number
  grade: string
}

export type PollutionRisk = {
  area: string
  pollution_types: string[]
  confirmed: number
  pending: number
  quality_records: number
  nutrient_records: number
  risk_level: string
}

export type EquipmentStatus = {
  total_equipment: number
  deployed: number
  with_calibration: number
  without_calibration: number
  calibration_coverage: string
  by_type: Record<string, number>
  calibration_summary: Record<string, number>
  equipment_list: {
    equipment_id: string
    type: string
    station: string
    status: string
    calibrations: number
    quality_data: number
    nutrient_data: number
    last_calibration?: string
  }[]
}

export type DependencyMap = {
  modules: string[]
  total_modules: number
  dependencies: Record<string, {
    provides_to: string[]
    depends_on: string[]
    role: string
  }>
}

/** 通用工作台类型：资源路由与动作接口的统一契约。 */
export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  hold: null
  actionTargets: Record<string, string>
  metrics: string[]
}

export type EntryRow = {
  id: number | string
  status?: string
  [field: string]: unknown
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page?: number
  size?: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 航次冲突交接视图 */
export type VoyageRowView = {
  id: number | string
  '航次编号': string
  '船舶名称': string
  status: string
  '窗口凭据': string
  '凭据状态': string
  '可出航': boolean
  '出航资格': string
  '接续窗口': string
  '失效原因': string
  '延迟原因': string
  '原预约状态': string
}

export type VoyageAlternative = {
  '航次编号': string
  '船舶名称': string
  原因: string
  '可出航窗口': string
  '原凭据': string
  '原凭据状态': string
}

export type AdjacentStation = {
  '站点编号': string
  '站点名称': string
  '调查海域': string
  '可出航窗口': string
  说明: string
}

export type VoyageWindowGroup = {
  '站点编号': string
  '站点名称': string
  '调查海域': string
  '窗口开始时间': string
  '窗口结束时间': string
  窗口: string
  '窗口凭据': string
  冲突: boolean
  航次: VoyageRowView[]
  '可出航': VoyageRowView[]
  受阻: VoyageRowView[]
  '可出航者': VoyageRowView | null
  受阻船舶: VoyageAlternative[]
  '另一艘可办窗口': string
  '接续位置': string
  邻站: AdjacentStation[]
}

export type VoyageEvent = {
  id: number
  时间: string
  '事件类型': string
  '航次编号': string
  '船舶名称': string
  '站点编号': string
  窗口: string
  '窗口凭据': string
  说明: string
}

export type VoyageDispatch = {
  id: number
  '调度编号': string
  '站点编号': string
  '窗口开始时间': string
  '窗口结束时间': string
  '航次编号': string
  '船舶名称': string
  '原凭据编号': string
  '接办状态': string
  '接办航次': string
  '接办说明': string
  '创建时间': string
}

export type VoyageConflict = {
  items: VoyageWindowGroup[]
  windows: VoyageWindowGroup[]
  events: VoyageEvent[]
  dispatches: VoyageDispatch[]
  summary: Record<string, number>
}
