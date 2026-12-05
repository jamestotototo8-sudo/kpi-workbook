"""The two native charts on the Dashboard, drawn from Monthly cell ranges."""

from __future__ import annotations

from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.utils import column_index_from_string

from .kpi_sql import MonthKpi
from .monthly_sheet import CHART_GROWTH_COLUMN, NET_REVENUE_COLUMN

REVENUE_CHART_TITLE = "Net revenue by month (light bar = partial month)"
GROWTH_CHART_TITLE = "Month-over-month growth (no point = n/a)"
REVENUE_CHART_ANCHOR, GROWTH_CHART_ANCHOR = "E4", "E22"
BAR_COLOUR, PARTIAL_BAR_COLOUR = "1F4E79", "F4B183"


def _monthly_ref(monthly_ws, col: str, last_month_row: int, header: bool) -> Reference:
    c = column_index_from_string(col)
    return Reference(monthly_ws, min_col=c, max_col=c, min_row=1 if header else 2,
                     max_row=last_month_row)


def _show_axes(chart, value_format: str) -> None:
    # openpyxl 3.1 leaves <c:delete> unset and Excel then hides both axes
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.y_axis.number_format = value_format
    chart.x_axis.tickLblPos = "low"  # month labels under the plot, not on the 0 line
    chart.legend = None
    chart.width, chart.height = 22, 8


def add_charts(dashboard, monthly_ws, months: list[MonthKpi]) -> None:
    """Two native charts on the Dashboard. Their series are cell ranges on
    Monthly, so they redraw whenever the formulas there recalculate.

    - bar chart of net revenue (Monthly column H) by month (column A); a
      partial month's bar is lighter so a 9-day December is not read as a
      collapse
    - line chart of month-over-month growth from Monthly column AH, which is
      column K with #N/A for n/a: such a month gets no point instead of a 0%
      point (a chart draws text as 0), and the line joins its neighbours

    No months, no charts."""
    if not months:
        return
    last = len(months) + 1
    months_ref = _monthly_ref(monthly_ws, "A", last, header=False)

    bar = BarChart()
    bar.type = "col"
    bar.title = REVENUE_CHART_TITLE
    bar.y_axis.title = "Net revenue"
    bar.add_data(_monthly_ref(monthly_ws, NET_REVENUE_COLUMN, last, header=True),
                 titles_from_data=True)
    bar.set_categories(months_ref)
    series = bar.series[0]
    series.graphicalProperties = GraphicalProperties(solidFill=BAR_COLOUR)
    for i, m in enumerate(months):
        if m.partial:
            series.dPt.append(DataPoint(idx=i, invertIfNegative=False,
                                        spPr=GraphicalProperties(solidFill=PARTIAL_BAR_COLOUR)))
    _show_axes(bar, "#,##0")
    dashboard.add_chart(bar, REVENUE_CHART_ANCHOR)

    line = LineChart()
    line.title = GROWTH_CHART_TITLE
    line.y_axis.title = "Growth on the month before"
    line.add_data(_monthly_ref(monthly_ws, CHART_GROWTH_COLUMN, last, header=True),
                  titles_from_data=True)
    line.set_categories(months_ref)
    line.series[0].marker.symbol = "circle"
    line.series[0].smooth = False  # a smoothed curve draws values no month had
    line.series[0].graphicalProperties.line.solidFill = BAR_COLOUR
    # LibreOffice draws #N/A as 0 unless the chart spans missing points; Excel
    # and Google Sheets skip #N/A either way. Each real month has a marker.
    line.display_blanks = "span"
    _show_axes(line, "0%")
    dashboard.add_chart(line, GROWTH_CHART_ANCHOR)
