function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function hexToRgb(hex) {
  const value = String(hex || '').replace('#', '')
  if (value.length === 3) {
    return [
      parseInt(value[0] + value[0], 16),
      parseInt(value[1] + value[1], 16),
      parseInt(value[2] + value[2], 16),
    ]
  }
  return [
    parseInt(value.slice(0, 2), 16) || 0,
    parseInt(value.slice(2, 4), 16) || 0,
    parseInt(value.slice(4, 6), 16) || 0,
  ]
}

export function withAlpha(hex, alpha) {
  const [r, g, b] = hexToRgb(hex)
  return `rgba(${r}, ${g}, ${b}, ${Math.max(0, Math.min(1, alpha))})`
}

export function mixColor(from, to, amount) {
  const a = hexToRgb(from)
  const b = hexToRgb(to)
  const t = Math.max(0, Math.min(1, amount))
  return `#${a
    .map((channel, index) =>
      Math.round(channel + (b[index] - channel) * t)
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`
}

function paletteColor(index, tokens) {
  const palette = tokens.palette || [tokens.primary]
  return palette[index % palette.length]
}

function tooltipShell(tokens) {
  return {
    confine: true,
    backgroundColor: tokens.surface,
    borderColor: tokens.border,
    borderWidth: 1,
    padding: [8, 10],
    textStyle: { color: tokens.text, fontSize: 12 },
    extraCssText: 'border-radius:12px;box-shadow:0 8px 24px rgba(15,23,42,.18);',
  }
}

function tooltipHtml(title, lines) {
  return `<strong>${escapeHtml(title)}</strong><br/>${lines
    .map((line) => escapeHtml(line))
    .join('<br/>')}`
}

function percent(part, total) {
  return total > 0 ? `${Math.round((part / total) * 1000) / 10}%` : '—'
}

function baseOption(tokens) {
  return {
    animationDuration: 650,
    animationEasing: 'cubicOut',
    textStyle: { fontFamily: tokens.fontFamily, color: tokens.text },
    aria: { enabled: true },
  }
}

export function donutOption(entries, tokens, { centerLabel = '', centerSub = '' } = {}) {
  const total = entries.reduce((sum, entry) => sum + entry.value, 0)
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) =>
        tooltipHtml(params.name, [
          `${params.value} (${percent(params.value, total)})`,
          ...(params.data?._lowSample ? ['Low sample'] : []),
        ]),
    },
    title: {
      text: String(centerLabel || total),
      subtext: centerSub || (centerLabel ? '' : 'total'),
      left: 'center',
      top: '32%',
      textAlign: 'center',
      textStyle: { color: tokens.text, fontSize: 22, fontWeight: 700 },
      subtextStyle: { color: tokens.muted, fontSize: 10 },
    },
    legend: {
      bottom: 0,
      left: 'center',
      type: 'scroll',
      icon: 'circle',
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: tokens.muted, fontSize: 11 },
      pageTextStyle: { color: tokens.muted },
      pageIconColor: tokens.primary,
      pageIconInactiveColor: tokens.border,
    },
    series: [
      {
        type: 'pie',
        radius: ['54%', '76%'],
        center: ['50%', '42%'],
        padAngle: 2,
        minAngle: 2,
        avoidLabelOverlap: true,
        cursor: 'default',
        label: { show: false },
        labelLine: { show: false },
        itemStyle: {
          borderRadius: 6,
          borderColor: tokens.surface,
          borderWidth: 2,
        },
        emphasis: {
          scale: true,
          scaleSize: 6,
          itemStyle: { shadowBlur: 16, shadowColor: withAlpha(tokens.primary, 0.3) },
        },
        data: entries.map((entry, index) => ({
          name: entry.label,
          value: entry.value,
          _profileUrl: entry._profileUrl,
          _lowSample: entry.lowSample,
          cursor: entry._profileUrl ? 'pointer' : 'default',
          itemStyle: { color: entry.color || paletteColor(index, tokens) },
        })),
      },
    ],
  }
}

export function compositionOption(entries, tokens) {
  const total = entries.reduce((sum, entry) => sum + entry.value, 0)
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) =>
        tooltipHtml(params.name, [
          `${params.data._count} (${percent(params.data._count, total)})`,
        ]),
    },
    legend: {
      bottom: 0,
      left: 'center',
      type: 'scroll',
      icon: 'circle',
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: tokens.muted, fontSize: 11 },
      pageTextStyle: { color: tokens.muted },
    },
    grid: { left: 0, right: 0, top: 6, bottom: 34 },
    xAxis: { type: 'value', max: total, show: false },
    yAxis: { type: 'category', data: ['total'], show: false },
    series: [
      {
        type: 'bar',
        stack: 'total',
        barWidth: 26,
        label: {
          show: true,
          color: tokens.onPrimary,
          fontWeight: 700,
          fontSize: 11,
          formatter: (params) =>
            params.data._count / total >= 0.1
              ? `${Math.round((params.data._count / total) * 100)}%`
              : '',
        },
        itemStyle: { borderColor: tokens.surface, borderWidth: 2, borderRadius: 5 },
        emphasis: { focus: 'series' },
        data: entries.map((entry, index) => ({
          name: entry.label,
          value: entry.value,
          _count: entry.value,
          _profileUrl: entry._profileUrl,
          cursor: entry._profileUrl ? 'pointer' : 'default',
          itemStyle: { color: entry.color || paletteColor(index, tokens) },
        })),
      },
    ],
  }
}

export function lollipopOption(entries, tokens) {
  const data = entries.map((entry) => ({
    name: entry.label,
    value: entry.value,
    _count: entry.value,
    _profileUrl: entry._profileUrl,
    _lowSample: entry.lowSample,
    cursor: entry._profileUrl ? 'pointer' : 'default',
  }))
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) =>
        tooltipHtml(params.data.name, [
          `Count: ${params.data._count}`,
          ...(params.data._lowSample ? ['Low sample'] : []),
        ]),
    },
    grid: { left: 112, right: 42, top: 6, bottom: 6 },
    xAxis: { type: 'value', show: false },
    yAxis: {
      type: 'category',
      inverse: true,
      data: entries.map((entry) => entry.label),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: tokens.muted,
        fontSize: 11,
        width: 100,
        overflow: 'truncate',
      },
    },
    series: [
      {
        type: 'bar',
        silent: true,
        barWidth: 4,
        data,
        itemStyle: {
          color: withAlpha(tokens.primary, 0.35),
          borderRadius: 4,
        },
        z: 1,
      },
      {
        type: 'scatter',
        symbolSize: 13,
        data,
        itemStyle: {
          color: tokens.primary,
          borderColor: tokens.surface,
          borderWidth: 2,
        },
        label: {
          show: true,
          position: 'right',
          distance: 8,
          color: tokens.text,
          fontWeight: 700,
          fontSize: 11,
          formatter: (params) => params.data._count,
        },
        emphasis: {
          scale: 1.35,
          itemStyle: { shadowBlur: 12, shadowColor: withAlpha(tokens.primary, 0.45) },
        },
        z: 3,
      },
    ],
  }
}

export function histogramOption(entries, tokens) {
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params) => {
        const data = params?.[0]?.data
        if (!data) return ''
        return tooltipHtml(data.name, [
          `Active: ${data._count}`,
          `Seen: ${data._seen}`,
          `Qualified: ${data._qualified}`,
          `Sent: ${data._sent}`,
          ...(data._lowSample ? ['Low sample'] : []),
        ])
      },
    },
    grid: { left: 8, right: 8, top: 14, bottom: entries.length > 6 ? 52 : 34, containLabel: true },
    xAxis: {
      type: 'category',
      data: entries.map((entry) => entry.label),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: tokens.border } },
      axisLabel: {
        color: tokens.muted,
        fontSize: 10,
        interval: 0,
        rotate: entries.length > 6 ? 35 : 0,
      },
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      axisLabel: { color: tokens.muted, fontSize: 10 },
      splitLine: { lineStyle: { color: tokens.grid } },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 38,
        data: entries.map((entry) => ({
          name: entry.label,
          value: entry.active,
          _count: entry.active,
          _seen: entry.seen,
          _qualified: entry.qualified,
          _sent: entry.sent,
          _lowSample: entry.lowSample,
          _profileUrl: entry._profileUrl,
          cursor: entry._profileUrl ? 'pointer' : 'default',
        })),
        itemStyle: {
          borderRadius: [8, 8, 2, 2],
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: tokens.secondary },
              { offset: 1, color: withAlpha(tokens.primary, 0.4) },
            ],
          },
        },
        emphasis: {
          itemStyle: {
            shadowBlur: 14,
            shadowColor: withAlpha(tokens.primary, 0.35),
          },
        },
      },
    ],
  }
}

export function gaugeOption(value, tokens, { label = '' } = {}) {
  const hasValue = value != null && Number.isFinite(Number(value))
  const percentValue = hasValue ? Math.max(0, Math.min(100, Number(value))) : 0
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      formatter: () => tooltipHtml(label || 'Rate', [hasValue ? `${percentValue.toFixed(1)}%` : 'No data']),
    },
    series: [
      {
        type: 'gauge',
        startAngle: 210,
        endAngle: -30,
        min: 0,
        max: 100,
        radius: '92%',
        center: ['50%', '56%'],
        progress: {
          show: true,
          width: 14,
          roundCap: true,
          itemStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 1,
              y2: 0,
              colorStops: [
                { offset: 0, color: tokens.secondary },
                { offset: 1, color: tokens.primary },
              ],
            },
          },
        },
        axisLine: {
          roundCap: true,
          lineStyle: { width: 14, color: [[1, tokens.surfaceAlt]] },
        },
        pointer: { show: false },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        anchor: { show: false },
        title: { show: false },
        detail: {
          offsetCenter: [0, '8%'],
          color: tokens.text,
          fontSize: 24,
          fontWeight: 700,
          formatter: () => (hasValue ? `${percentValue.toFixed(0)}%` : '—'),
        },
        data: [{ value: percentValue, name: label }],
      },
    ],
  }
}

export function treemapOption(entries, tokens) {
  const total = entries.reduce((sum, entry) => sum + entry.value, 0)
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) =>
        tooltipHtml(params.name, [
          `${params.value} (${percent(params.value, total)})`,
        ]),
    },
    series: [
      {
        type: 'treemap',
        roam: false,
        nodeClick: false,
        breadcrumb: { show: false },
        squareRatio: 1.2,
        label: {
          show: true,
          formatter: (params) =>
            `${params.name}\n${params.value}`,
          fontSize: 11,
          lineHeight: 15,
          overflow: 'truncate',
          color: tokens.onPrimary,
          textShadowColor: 'rgba(0,0,0,.25)',
          textShadowBlur: 3,
        },
        upperLabel: { show: false },
        itemStyle: {
          borderColor: tokens.surface,
          borderWidth: 2,
          gapWidth: 2,
          borderRadius: 6,
        },
        emphasis: { itemStyle: { shadowBlur: 16, shadowColor: 'rgba(15,23,42,.25)' } },
        data: entries.map((entry, index) => ({
          name: entry.label,
          value: entry.value,
          _profileUrl: entry._profileUrl,
          cursor: entry._profileUrl ? 'pointer' : 'default',
          itemStyle: { color: entry.color || paletteColor(index, tokens) },
        })),
      },
    ],
  }
}

export function funnelOption(stages, tokens) {
  const colors = [tokens.primary, tokens.secondary, tokens.success]
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) => {
        const stage = stages.find((item) => item.label === params.name)
        return tooltipHtml(params.name, [
          `Profiles: ${params.value}`,
          `Of seen: ${stage?.rate == null ? '—' : percent(stage.value, stages[0]?.value || 0)}`,
        ])
      },
    },
    series: [
      {
        type: 'funnel',
        left: 8,
        right: 8,
        top: 8,
        bottom: 8,
        minSize: '24%',
        gap: 4,
        sort: 'none',
        label: {
          show: true,
          position: 'inside',
          color: tokens.onPrimary,
          fontWeight: 700,
          fontSize: 12,
          formatter: (params) =>
            `${params.name}  ${params.value}`,
        },
        itemStyle: { borderColor: tokens.surface, borderWidth: 2, borderRadius: 6 },
        emphasis: { label: { fontWeight: 800 } },
        data: stages.map((stage, index) => ({
          name: stage.label,
          value: stage.value,
          itemStyle: { color: colors[index % colors.length] },
        })),
      },
    ],
  }
}

export function bucketRateOption(rows, tokens) {
  const dataObject = (row, value) => ({
    name: row.label,
    value,
    _row: row,
    _profileUrl: row._profileUrl,
    cursor: row._profileUrl ? 'pointer' : 'default',
  })
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) => {
        const row = params.data?._row
        if (!row) return ''
        return tooltipHtml(row.label, [
          `Seen: ${row.seen}`,
          `Qualified: ${row.qualified} (${percent(row.qualified, row.seen)})`,
          `Sent: ${row.sent} (${percent(row.sent, row.seen)})`,
          ...(row.lowSample ? ['Low sample'] : []),
        ])
      },
    },
    legend: {
      bottom: 0,
      left: 'center',
      icon: 'circle',
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: tokens.muted, fontSize: 11 },
    },
    grid: { left: 112, right: 30, top: 10, bottom: 34 },
    xAxis: {
      type: 'value',
      minInterval: 1,
      splitLine: { lineStyle: { color: tokens.grid } },
      axisLabel: { color: tokens.muted, fontSize: 10 },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map((row) => row.label),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: tokens.muted,
        fontSize: 11,
        width: 100,
        overflow: 'truncate',
      },
    },
    series: [
      {
        name: 'Seen',
        type: 'bar',
        barWidth: 16,
        data: rows.map((row) => dataObject(row, row.seen)),
        itemStyle: { color: withAlpha(tokens.primary, 0.25), borderRadius: 8 },
        z: 1,
      },
      {
        name: 'Qualified',
        type: 'scatter',
        symbolSize: 11,
        data: rows.map((row) => dataObject(row, row.qualified)),
        itemStyle: { color: tokens.success, borderColor: tokens.surface, borderWidth: 2 },
        z: 3,
      },
      {
        name: 'Sent',
        type: 'scatter',
        symbolSize: 11,
        data: rows.map((row) => dataObject(row, row.sent)),
        itemStyle: { color: tokens.primary, borderColor: tokens.surface, borderWidth: 2 },
        z: 4,
      },
    ],
  }
}

export function heatmapOption(model, tokens) {
  const pointMap = new Map(
    model.points.map((point) => [`${point.x}:${point.y}`, point]),
  )
  const data = []
  for (let y = 0; y < model.yValues.length; y += 1) {
    for (let x = 0; x < model.xValues.length; x += 1) {
      const point = pointMap.get(`${x}:${y}`) || null
      const count = point?.count || 0
      const strength = point ? 0.18 + 0.72 * (count / model.max) : 0
      data.push({
        value: [x, y, count],
        _point: point,
        itemStyle: {
          color: point
            ? mixColor(tokens.surfaceAlt, tokens.primary, strength)
            : tokens.surfaceAlt,
          borderColor: tokens.surface,
          borderWidth: 2,
          borderRadius: 5,
        },
        label: {
          show: true,
          formatter: () => (count > 0 ? String(count) : ''),
          color:
            strength > 0.5 ? tokens.onPrimary : tokens.text,
          fontWeight: 700,
          fontSize: 11,
        },
      })
    }
  }
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) => {
        const point = params.data?._point
        if (!point) {
          const [x, y] = params.value || []
          return tooltipHtml(
            `${model.xValues[x] ?? ''} × ${model.yValues[y] ?? ''}`,
            ['No overlap recorded'],
          )
        }
        return tooltipHtml(`${point.first} × ${point.second}`, [
          `Profiles: ${point.count}`,
          `Qualified: ${point.qualified}`,
          `Sent: ${point.sent}`,
        ])
      },
    },
    grid: { left: 132, right: 18, top: 10, bottom: 70, containLabel: false },
    xAxis: {
      type: 'category',
      data: model.xValues,
      splitArea: { show: false },
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: tokens.muted,
        fontSize: 10,
        interval: 0,
        rotate: model.xValues.length > 4 ? 32 : 0,
        width: model.xValues.length <= 2 ? 150 : 74,
        overflow: 'truncate',
      },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: model.yValues,
      splitArea: { show: false },
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: tokens.muted,
        fontSize: 10,
        width: 120,
        overflow: 'truncate',
      },
    },
    series: [
      {
        type: 'heatmap',
        data,
        label: { show: true },
        emphasis: {
          itemStyle: {
            borderColor: tokens.primary,
            borderWidth: 2,
            shadowBlur: 14,
            shadowColor: withAlpha(tokens.primary, 0.35),
          },
        },
      },
    ],
  }
}

export function trendOption(entries, dataKey, tokens, { percent: asPercent = false, unit = '' } = {}) {
  const values = entries.map((entry) =>
    entry[dataKey] == null
      ? null
      : { value: entry[dataKey], _entry: entry },
  )
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'axis',
      formatter: (params) => {
        const entry = params?.[0]?.data?._entry
        const value = params?.[0]?.value
        if (!entry) return ''
        return tooltipHtml(entry.runId, [
          asPercent
            ? `Coverage: ${percent(value, 1)}`
            : `Median age: ${value == null ? '—' : `${Math.round(value * 10) / 10}${unit}`}`,
          `Profiles: ${entry.profiles}`,
        ])
      },
    },
    grid: { left: 8, right: 12, top: 16, bottom: 30, containLabel: true },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: entries.map((entry) => entry.label),
      axisLine: { lineStyle: { color: tokens.border } },
      axisTick: { show: false },
      axisLabel: { color: tokens.muted, fontSize: 10, interval: 'auto' },
    },
    yAxis: {
      type: 'value',
      scale: !asPercent,
      max: asPercent ? 1 : null,
      axisLabel: {
        color: tokens.muted,
        fontSize: 10,
        formatter: asPercent
          ? (value) => `${Math.round(value * 100)}%`
          : (value) => `${value}${unit}`,
      },
      splitLine: { lineStyle: { color: tokens.grid } },
    },
    series: [
      {
        type: 'line',
        smooth: 0.35,
        connectNulls: false,
        symbol: 'circle',
        symbolSize: 7,
        lineStyle: { width: 3, color: tokens.primary },
        itemStyle: {
          color: tokens.primary,
          borderColor: tokens.surface,
          borderWidth: 2,
        },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: withAlpha(tokens.primary, 0.32) },
              { offset: 1, color: withAlpha(tokens.primary, 0.02) },
            ],
          },
        },
        emphasis: {
          scale: 1.3,
          itemStyle: { shadowBlur: 12, shadowColor: withAlpha(tokens.primary, 0.45) },
        },
        data: values,
      },
    ],
  }
}

export function divergingAgeGapOption(entries, tokens) {
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) =>
        tooltipHtml(params.data.name, [`Profiles: ${params.data._count}`]),
    },
    grid: { left: 10, right: 10, top: 20, bottom: 28, containLabel: true },
    xAxis: {
      type: 'category',
      data: entries.map((entry) => entry.label),
      axisLine: { lineStyle: { color: tokens.border } },
      axisTick: { show: false },
      axisLabel: {
        color: tokens.muted,
        fontSize: 10,
        interval: 0,
        width: 104,
        overflow: 'break',
      },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: tokens.muted, fontSize: 10 },
      splitLine: { lineStyle: { color: tokens.grid } },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 34,
        label: {
          show: true,
          position: 'top',
          color: tokens.text,
          fontWeight: 700,
          fontSize: 10,
          formatter: (params) => params.data._count,
        },
        data: entries.map((entry) => {
          const signed = entry.sign < 0 ? -entry.value : entry.value
          const color =
            entry.sign < 0
              ? tokens.primary
              : entry.sign > 0
                ? tokens.tertiary
                : tokens.secondary
          return {
            name: entry.label,
            value: signed,
            _count: entry.value,
            itemStyle: { color, borderRadius: [6, 6, 6, 6] },
          }
        }),
      },
    ],
  }
}

export function radialCoverageOption(entries, tokens) {
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) => {
        const entry = params.data?._entry
        if (!entry) return ''
        return tooltipHtml(entry.label, [
          `${entry.count} / ${entry.total} (${percent(entry.rate, 1)})`,
        ])
      },
    },
    polar: { radius: ['16%', '76%'] },
    angleAxis: {
      type: 'category',
      data: entries.map((entry) => entry.label),
      startAngle: 90,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: tokens.muted,
        fontSize: 10,
        interval: 0,
        width: 68,
        overflow: 'truncate',
      },
    },
    radiusAxis: {
      max: 100,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { show: false },
      splitLine: { show: false },
    },
    series: [
      {
        type: 'bar',
        coordinateSystem: 'polar',
        roundCap: true,
        barWidth: '56%',
        data: entries.map((entry, index) => ({
          name: entry.label,
          value: entry.rate * 100,
          _entry: entry,
          _profileUrl: entry._profileUrl,
          cursor: entry._profileUrl ? 'pointer' : 'default',
          itemStyle: {
            color: {
              type: 'linear',
              x: 0,
              y: 0,
              x2: 1,
              y2: 1,
              colorStops: [
                { offset: 0, color: paletteColor(index, tokens) },
                { offset: 1, color: withAlpha(paletteColor(index, tokens), 0.5) },
              ],
            },
          },
        })),
        emphasis: {
          itemStyle: {
            shadowBlur: 14,
            shadowColor: withAlpha(tokens.primary, 0.4),
          },
        },
      },
    ],
  }
}

export function runScatterOption(points, tokens) {
  const reasons = [...new Set(points.map((point) => point.stopReason))]
  return {
    ...baseOption(tokens),
    tooltip: {
      ...tooltipShell(tokens),
      trigger: 'item',
      formatter: (params) => {
        const point = params.data?._point
        if (!point) return ''
        return tooltipHtml(point.runId, [
          `Profiles: ${point.profiles}`,
          `Duration: ${(Math.round(point.durationMinutes * 10) / 10).toFixed(1)} min`,
          `Likes: ${point.likes}`,
          `Stop reason: ${point.stopReason}`,
        ])
      },
    },
    legend: {
      bottom: 0,
      left: 'center',
      type: 'scroll',
      icon: 'circle',
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: tokens.muted, fontSize: 11 },
      pageTextStyle: { color: tokens.muted },
    },
    grid: { left: 12, right: 16, top: 22, bottom: 62, containLabel: true },
    xAxis: {
      type: 'value',
      name: 'Profiles',
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: { color: tokens.muted, fontSize: 10 },
      minInterval: 1,
      axisLabel: { color: tokens.muted, fontSize: 10 },
      splitLine: { lineStyle: { color: tokens.grid } },
    },
    yAxis: {
      type: 'value',
      name: 'Minutes',
      nameTextStyle: { color: tokens.muted, fontSize: 10 },
      axisLabel: { color: tokens.muted, fontSize: 10 },
      splitLine: { lineStyle: { color: tokens.grid } },
    },
    series: reasons.map((reason, index) => ({
      name: reason,
      type: 'scatter',
      symbolSize: (value) =>
        Math.min(34, 12 + Math.sqrt(Number(value?.[2] || 0)) * 4),
      itemStyle: {
        color: withAlpha(paletteColor(index, tokens), 0.78),
        borderColor: tokens.surface,
        borderWidth: 2,
      },
      emphasis: {
        scale: 1.2,
        itemStyle: { shadowBlur: 16, shadowColor: withAlpha(tokens.primary, 0.35) },
      },
      data: points
        .filter((point) => point.stopReason === reason)
        .map((point) => ({
          name: point.runId,
          value: [point.profiles, point.durationMinutes, point.likes],
          _point: point,
          _profileUrl: point._profileUrl,
          cursor: point._profileUrl ? 'pointer' : 'default',
        })),
    })),
  }
}
