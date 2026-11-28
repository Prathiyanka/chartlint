"""Input adapters (format → ChartSpec) and the Vega-Lite compiler (ChartSpec → render).

Figure inspection lives in :mod:`chartlint.adapters.matplotlib_figure` and isn't imported
here, because it needs the optional matplotlib extra.
"""

from chartlint.adapters.base import AdapterError, AdapterResult, InputAdapter
from chartlint.adapters.matplotlib_static import MatplotlibStaticAdapter, parse_matplotlib
from chartlint.adapters.vega_lite import VegaLiteAdapter, parse_vega_lite
from chartlint.adapters.vega_lite_compile import to_vega_lite

__all__ = [
    "AdapterError",
    "AdapterResult",
    "InputAdapter",
    "MatplotlibStaticAdapter",
    "VegaLiteAdapter",
    "parse_matplotlib",
    "parse_vega_lite",
    "to_vega_lite",
]
