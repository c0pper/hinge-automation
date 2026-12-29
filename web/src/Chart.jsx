import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { registerCharts } from './charts/register.js'
import { prefersReducedMotion } from './charts/tokens.js'

export function Chart({
  option,
  height = 240,
  ariaLabel,
  onSelect = null,
  className = '',
}) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const selectRef = useRef(onSelect)
  const lastOptionKeyRef = useRef('')
  const lastReducedRef = useRef(null)

  useEffect(() => {
    selectRef.current = onSelect
  }, [onSelect])

  useEffect(() => {
    if (!containerRef.current) return undefined
    registerCharts()
    const chart = echarts.init(containerRef.current, null, { renderer: 'svg' })
    chartRef.current = chart
    const handleClick = (params) => {
      const url = params?.data?._profileUrl
      if (url && selectRef.current) selectRef.current(url)
    }
    chart.on('click', handleClick)
    const observer =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver(() => chart.resize())
    observer?.observe(containerRef.current)
    return () => {
      observer?.disconnect()
      chart.off('click', handleClick)
      chart.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart || !option) return
    const reduced = prefersReducedMotion()
    const optionKey = JSON.stringify(option, (key, value) =>
      typeof value === 'function' ? undefined : value,
    )
    if (
      lastOptionKeyRef.current === optionKey &&
      lastReducedRef.current === reduced
    ) {
      return
    }
    lastOptionKeyRef.current = optionKey
    lastReducedRef.current = reduced
    chart.setOption(
      {
        ...option,
        animation: option.animation === false ? false : !reduced,
      },
      { notMerge: true },
    )
  }, [option])

  return (
    <div
      ref={containerRef}
      className={`chart-canvas ${className}`.trim()}
      style={{ height }}
      role="img"
      aria-label={ariaLabel}
    />
  )
}

export function ChartDataTable({
  columns,
  rows,
  caption,
  summary = 'View data',
  defaultOpen = false,
}) {
  if (!rows?.length) return null
  return (
    <details className="chart-data-details" open={defaultOpen || undefined}>
      <summary>{summary}</summary>
      <div className="table-scroll">
        <table className="compact-table chart-data-table">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.key} scope="col">
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.key ?? index}>
                {columns.map((column, columnIndex) =>
                  columnIndex === 0 ? (
                    <th key={column.key} scope="row">
                      {column.render
                        ? column.render(row)
                        : row[column.key]}
                    </th>
                  ) : (
                    <td key={column.key} className={column.className || ''}>
                      {column.render
                        ? column.render(row)
                        : row[column.key]}
                    </td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}
