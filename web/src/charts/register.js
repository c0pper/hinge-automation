import { use } from 'echarts/core'
import {
  BarChart,
  FunnelChart,
  GaugeChart,
  HeatmapChart,
  LineChart,
  PieChart,
  ScatterChart,
  TreemapChart,
} from 'echarts/charts'
import {
  AriaComponent,
  GridComponent,
  LegendComponent,
  PolarComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { SVGRenderer } from 'echarts/renderers'

let registered = false

export function registerCharts() {
  if (registered) return
  use([
    BarChart,
    FunnelChart,
    GaugeChart,
    HeatmapChart,
    LineChart,
    PieChart,
    ScatterChart,
    TreemapChart,
    AriaComponent,
    GridComponent,
    LegendComponent,
    PolarComponent,
    TitleComponent,
    TooltipComponent,
    SVGRenderer,
  ])
  registered = true
}
