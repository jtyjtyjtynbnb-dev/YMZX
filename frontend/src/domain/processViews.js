export const PROCESS_VIEWS = [
  { id: 'overview', label: '全域总览' },
  { id: 'well', label: '单井监测', match: (s) => s.type.includes('井') },
  { id: 'station', label: '集输站', match: (s) => s.type.includes('站') },
  { id: 'water', label: '水源井', match: (s) => s.type === '水源井' },
  { id: 'boiler', label: '锅炉设备', match: (s) => s.type.includes('锅炉') },
  { id: 'separation', label: '联合站', match: (s) => s.type === '联合站' },
  { id: 'injection', label: '注水井', match: (s) => s.type === '注水井' },
  { id: 'statistics', label: '生产统计' },
  { id: 'metering', label: '计量配置' }
]

export const SITE_TYPES = ['单井', '水源井', '注水井', '集输站', '锅炉设备', '联合站', '计量点']
export const SITE_STATUSES = ['运行', '检修', '报警', '停机']

export function findView(id) {
  return PROCESS_VIEWS.find((v) => v.id === id) || PROCESS_VIEWS[0]
}

export function matchSites(viewId, sites = []) {
  const view = findView(viewId)
  if (!view.match) return []
  return sites.filter(view.match)
}
