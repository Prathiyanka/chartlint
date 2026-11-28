"""Read matplotlib code **without running it**: the adapter the public API uses.

The source is parsed with :func:`ast.parse` and walked. Nothing is executed, imported or
evaluated: data comes only from literals (read with :func:`ast.literal_eval`, which accepts
nothing but literal syntax), and every statement must match the supported subset below.
Anything else is rejected with its line number and a pointer to the CLI, which runs the
script on the user's own machine.

Supported (``plt`` is any alias of ``matplotlib.pyplot``, ``ax`` any Axes name):

* ``import matplotlib.pyplot as plt``, ``from matplotlib import pyplot as plt``,
  ``import matplotlib`` with ``matplotlib.use(...)``
* ``fig, ax = plt.subplots(figsize=(w, h))``, ``fig = plt.figure(figsize=(w, h))``,
  ``ax = plt.gca()``, ``ax2 = ax.twinx()`` / ``plt.twinx()``, ``fig.set_size_inches(w, h)``
* names bound to literal data: ``sales = [96, 97.5, 99]``, ``labels = ["Q1", "Q2"]``
* ``bar``, ``barh``, ``plot``, ``scatter`` and ``pie``, on ``plt`` or an Axes, with literal
  data or names bound to literals (``plot(y)`` uses 0, 1, 2, ...; ``range(n)`` is allowed)
* scatter sizes as a literal list, or ``[v ** 2 for v in values]``-style comprehensions,
  which are read symbolically: a size proportional to ``v ** 2`` means the *radius* tracks
  the value
* ``set_xlim``/``set_ylim``/``xlim``/``ylim`` (both ends, one end, or a tuple),
  ``invert_xaxis``/``invert_yaxis``, ``set_xscale``/``set_yscale``/``xscale``/``yscale``
  with ``"linear"`` or ``"log"``
* ``set_xlabel``/``set_ylabel``/``set_title``, ``xlabel``/``ylabel``/``title``,
  ``fig.suptitle``
* hiding ticks: ``set_xticks([])``/``set_yticks([])``/``xticks([])``/``yticks([])`` and
  ``tick_params(labelleft=False, left=False, labelbottom=False, bottom=False)``
* styling and output calls are accepted and ignored: ``legend``, ``grid``, ``tight_layout``,
  ``show``, ``savefig``, ``close``, and style keywords such as ``color`` or ``marker``

Not supported: loops, conditionals, functions, any other import (numpy, pandas, ...),
values computed at runtime, file reads, several subplots, and any call not listed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Literal, NoReturn

from chartlint.adapters._matplotlib_model import (
    DEFAULT_FIGSIZE,
    MplAxes,
    MplAxis,
    MplChart,
    MplSeries,
    SeriesKind,
    build_spec,
)
from chartlint.adapters.base import AdapterError, AdapterResult
from chartlint.spec import DEFAULT_MAX_ROWS, Scalar, SourceKind

MAX_SOURCE_CHARS = 200_000
MAX_POINTS = 100_000
CLI_HINT = (
    "check it with the CLI instead, which runs the script on your machine: "
    "`chartlint check script.py`"
)

_IGNORED_CALLS = frozenset({"legend", "grid", "tight_layout", "show", "savefig", "close", "draw"})
_STYLE_KWARGS = frozenset(
    {
        "color", "c", "colors", "alpha", "linewidth", "lw", "linestyle", "ls", "marker",
        "markersize", "ms", "markerfacecolor", "markeredgecolor", "edgecolor", "ec",
        "facecolor", "fc", "zorder", "width", "height", "align", "hatch", "cmap",
        "autopct", "startangle", "explode", "shadow", "counterclock", "wedgeprops",
        "textprops", "labeldistance", "pctdistance", "radius", "fontsize", "rotation",
        "drawstyle", "solid_capstyle", "edgecolors", "linewidths",
    }
)  # fmt: skip
_PLOT_KINDS: dict[str, SeriesKind] = {
    "bar": "bar",
    "barh": "barh",
    "plot": "line",
    "scatter": "scatter",
    "pie": "pie",
}


def _fail(node: ast.AST | None, what: str) -> NoReturn:
    line = getattr(node, "lineno", None)
    where = f"Line {line}: " if line else ""
    raise AdapterError(
        "unsupported",
        f"{where}{what} isn't supported in the web version, which reads matplotlib code "
        f"without running it. To {CLI_HINT[0].lower()}{CLI_HINT[1:]}.",
        path=f"line {line}" if line else "",
    )


def _dotted(node: ast.expr) -> str | None:
    """``plt.gca`` → "plt.gca"; None for anything that isn't a plain name chain."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _source_of(node: ast.AST, source: str) -> str:
    text = ast.get_source_segment(source, node) or type(node).__name__
    return text if len(text) <= 60 else text[:57] + "..."


@dataclass(frozen=True)
class _Sizes:
    """Scatter sizes read symbolically from a comprehension over literal values."""

    values: list[float]
    mapping: Literal["area", "radius"]


class _Parser:
    def __init__(self, source: str) -> None:
        self.source = source
        self.pyplot: set[str] = set()  # names bound to matplotlib.pyplot
        self.matplotlib: set[str] = set()  # names bound to the matplotlib package
        self.literals: dict[str, object] = {}
        self.figures: set[str] = set()
        self.axes_names: dict[str, MplAxes] = {}
        self.axes: list[MplAxes] = []  # in creation order; twins share axes[0]'s x
        self.twins: set[int] = set()  # ids of Axes created by twinx
        self.current: MplAxes | None = None
        self.figsize: tuple[float, float] = DEFAULT_FIGSIZE
        self.figsize_explicit = False

    # --- helpers ---------------------------------------------------------------------

    def what(self, node: ast.AST) -> str:
        return f"`{_source_of(node, self.source)}`"

    def current_axes(self) -> MplAxes:
        if self.current is None:
            self.new_axes()
        assert self.current is not None
        return self.current

    def new_axes(self, *, twin: bool = False, node: ast.AST | None = None) -> MplAxes:
        if self.axes and not twin:
            _fail(node, "a second set of axes (several subplots)")
        axes = MplAxes()
        self.axes.append(axes)
        if twin:
            self.twins.add(id(axes))
        self.current = axes
        return axes

    def literal(self, node: ast.expr) -> object:
        """A literal value, or a name bound to one. Never evaluates anything else."""
        if isinstance(node, ast.Name):
            if node.id in self.literals:
                return self.literals[node.id]
            _fail(node, f"the variable `{node.id}` (only names bound to literal data are read)")
        if isinstance(node, ast.Call) and _dotted(node.func) in ("range", "list"):
            return self.range_call(node)
        try:
            return ast.literal_eval(node)
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            _fail(node, f"the computed value {self.what(node)}")

    def range_call(self, node: ast.Call) -> list[int]:
        name = _dotted(node.func)
        if name == "list" and len(node.args) == 1 and isinstance(node.args[0], ast.Call):
            return self.range_call(node.args[0])
        if name != "range" or node.keywords or not 1 <= len(node.args) <= 3:
            _fail(node, f"the call {self.what(node)}")
        bounds: list[int] = []
        for arg in node.args:
            bound = self.literal(arg)
            if not isinstance(bound, int) or isinstance(bound, bool):
                _fail(node, f"{self.what(node)} with non-integer bounds")
            bounds.append(bound)
        values = range(*bounds)
        if len(values) > MAX_POINTS:
            _fail(node, f"more than {MAX_POINTS:,} points")
        return list(values)

    def numbers(self, node: ast.expr, what: str) -> list[float]:
        value = self.literal(node)
        if not isinstance(value, list | tuple) or not value:
            _fail(node, f"{what} that isn't a non-empty list of numbers")
        if len(value) > MAX_POINTS:
            _fail(node, f"more than {MAX_POINTS:,} points")
        if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in value):
            _fail(node, f"{what} containing something other than numbers")
        return [float(v) for v in value]

    def scalars(self, node: ast.expr, what: str) -> list[Scalar]:
        value = self.literal(node)
        if not isinstance(value, list | tuple) or not value:
            _fail(node, f"{what} that isn't a non-empty list")
        if len(value) > MAX_POINTS:
            _fail(node, f"more than {MAX_POINTS:,} points")
        out: list[Scalar] = []
        for v in value:
            if isinstance(v, bool) or not isinstance(v, int | float | str):
                _fail(node, f"{what} containing {type(v).__name__} values")
            out.append(v)
        return out

    def text(self, node: ast.expr) -> str:
        value = self.literal(node)
        if not isinstance(value, str):
            _fail(node, f"the non-text label {self.what(node)}")
        return value

    def number(self, node: ast.expr) -> float:
        value = self.literal(node)
        if isinstance(value, bool) or not isinstance(value, int | float):
            _fail(node, f"the non-numeric value {self.what(node)}")
        return float(value)

    # --- statements ------------------------------------------------------------------

    def run(self, tree: ast.Module) -> MplChart:
        for stmt in tree.body:
            self.statement(stmt)
        if not self.axes or not any(a.series for a in self.axes):
            raise AdapterError(
                "unsupported",
                "The code doesn't draw a chart: no bar, barh, plot, scatter or pie call found.",
            )
        return MplChart(
            axes=self.axes, figsize=self.figsize, figsize_explicit=self.figsize_explicit
        )

    def statement(self, stmt: ast.stmt) -> None:
        if isinstance(stmt, ast.Import):
            self.import_(stmt)
        elif isinstance(stmt, ast.ImportFrom):
            self.import_from(stmt)
        elif isinstance(stmt, ast.Assign):
            self.assign(stmt)
        elif isinstance(stmt, ast.Expr):
            if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                return  # a docstring or bare string
            if not isinstance(stmt.value, ast.Call):
                _fail(stmt, f"the expression {self.what(stmt)}")
            self.call(stmt.value)
        else:
            kinds = {
                ast.For: "a loop",
                ast.While: "a loop",
                ast.If: "a conditional",
                ast.FunctionDef: "a function definition",
                ast.AsyncFunctionDef: "a function definition",
                ast.ClassDef: "a class definition",
                ast.With: "a `with` block",
                ast.Try: "a try block",
                ast.AugAssign: "updating a variable",
            }
            _fail(stmt, next((v for k, v in kinds.items() if isinstance(stmt, k)), self.what(stmt)))

    def import_(self, stmt: ast.Import) -> None:
        for alias in stmt.names:
            if alias.name == "matplotlib.pyplot" and alias.asname:
                self.pyplot.add(alias.asname)
            elif alias.name == "matplotlib.pyplot":
                self.matplotlib.add("matplotlib")
            elif alias.name == "matplotlib":
                self.matplotlib.add(alias.asname or "matplotlib")
            else:
                _fail(stmt, f"importing `{alias.name}`")

    def import_from(self, stmt: ast.ImportFrom) -> None:
        for alias in stmt.names:
            if stmt.module == "matplotlib" and alias.name == "pyplot":
                self.pyplot.add(alias.asname or "pyplot")
            else:
                _fail(stmt, f"importing `{alias.name}` from `{stmt.module}`")

    def assign(self, stmt: ast.Assign) -> None:
        if len(stmt.targets) != 1:
            _fail(stmt, "chained assignment")
        target, value = stmt.targets[0], stmt.value
        if isinstance(value, ast.Call) and self.is_chart_call(value):
            result = self.call(value)
            self.bind(target, result, stmt)
            return
        if not isinstance(target, ast.Name):
            _fail(stmt, f"the assignment {self.what(stmt)}")
        if isinstance(value, ast.ListComp):
            self.literals[target.id] = self.comprehension(value)
            return
        self.literals[target.id] = self.literal(value)

    def bind(self, target: ast.expr, result: object, stmt: ast.stmt) -> None:
        if isinstance(target, ast.Tuple) and isinstance(result, tuple):
            names = [t.id for t in target.elts if isinstance(t, ast.Name)]
            if len(names) != len(target.elts) or len(names) != len(result):
                _fail(stmt, f"the assignment {self.what(stmt)}")
            for name, value in zip(names, result, strict=True):
                self.bind_name(name, value)
        elif isinstance(target, ast.Name):
            self.bind_name(target.id, result)
        else:
            _fail(stmt, f"the assignment {self.what(stmt)}")

    def bind_name(self, name: str, value: object) -> None:
        self.literals.pop(name, None)
        if isinstance(value, MplAxes):
            self.axes_names[name] = value
        elif value == "figure":
            self.figures.add(name)
        # Anything else (the artists a plot call returns) is simply not tracked.

    # --- calls -----------------------------------------------------------------------

    def is_chart_call(self, call: ast.Call) -> bool:
        name = _dotted(call.func)
        if name is None or "." not in name:
            return False
        head = name.split(".")[0]
        return (
            head in self.pyplot
            or head in self.matplotlib
            or head in self.axes_names
            or head in self.figures
        )

    def call(self, call: ast.Call) -> object:
        func = call.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Call)
            and self.is_chart_call(func.value)
        ):  # plt.gca().invert_yaxis(): call a method on what the inner call returns
            target = self.call(func.value)
            if isinstance(target, MplAxes):
                return self.axes_call(target, func.attr, call)
            if target == "figure":
                return self.figure_call(func.attr, call)
            _fail(call, f"the call {self.what(call)}")
        name = _dotted(func)
        if name is None or "." not in name:
            _fail(call, f"the call {self.what(call)}")
        receiver, method = name.rsplit(".", 1)
        if receiver in self.pyplot or (
            receiver == "matplotlib.pyplot" and "matplotlib" in self.matplotlib
        ):
            return self.pyplot_call(method, call)
        if receiver in self.matplotlib and method == "use":
            return None  # choosing a backend changes nothing that's drawn
        if receiver in self.axes_names:
            return self.axes_call(self.axes_names[receiver], method, call)
        if receiver in self.figures:
            return self.figure_call(method, call)
        _fail(call, f"the call {self.what(call)}")

    def check_kwargs(self, call: ast.Call, allowed: frozenset[str]) -> dict[str, ast.expr]:
        out: dict[str, ast.expr] = {}
        for kw in call.keywords:
            if kw.arg is None:
                _fail(call, "`**` keyword unpacking")
            if kw.arg in allowed:
                out[kw.arg] = kw.value
            elif kw.arg not in _STYLE_KWARGS:
                _fail(call, f"the keyword `{kw.arg}=` in {self.what(call)}")
        return out

    def figsize_from(self, call: ast.Call) -> None:
        kwargs = self.check_kwargs(call, frozenset({"figsize", "nrows", "ncols", "dpi"}))
        if "figsize" in kwargs:
            size = self.literal(kwargs["figsize"])
            if (
                not isinstance(size, list | tuple)
                or len(size) != 2
                or not all(isinstance(v, int | float) and v > 0 for v in size)
            ):
                _fail(call, "a figsize that isn't two positive numbers")
            self.figsize = (float(size[0]), float(size[1]))
            self.figsize_explicit = True
        for key in ("nrows", "ncols"):
            if key in kwargs and self.literal(kwargs[key]) != 1:
                _fail(call, "several subplots")

    def pyplot_call(self, method: str, call: ast.Call) -> object:
        if method == "subplots":
            if call.args and [self.literal(a) for a in call.args] not in ([1], [1, 1]):
                _fail(call, "several subplots")
            self.figsize_from(call)
            return ("figure", self.new_axes(node=call))
        if method == "figure":
            self.figsize_from(call)
            return "figure"
        if method == "gca":
            return self.current_axes()
        if method == "twinx":
            return self.twin(self.current_axes(), call)
        if method == "gcf":
            return "figure"
        if method in ("xlim", "ylim", "xlabel", "ylabel", "title", "xscale", "yscale"):
            mapped = {"title": "set_title"}.get(method, f"set_{method}")
            return self.axes_call(self.current_axes(), mapped, call)
        if method in ("xticks", "yticks"):
            return self.axes_call(self.current_axes(), f"set_{method}", call)
        if method == "suptitle":
            return self.figure_call(method, call)
        return self.axes_call(self.current_axes(), method, call)

    def figure_call(self, method: str, call: ast.Call) -> object:
        if method in _IGNORED_CALLS:
            return None
        if method == "set_size_inches":
            raw: object = (
                self.literal(call.args[0])
                if len(call.args) == 1
                else [self.literal(a) for a in call.args]
            )
            if (
                not isinstance(raw, list | tuple)
                or len(raw) != 2
                or not all(isinstance(v, int | float) and not isinstance(v, bool) for v in raw)
                or min(float(v) for v in raw) <= 0
            ):
                _fail(call, "a figure size that isn't two positive numbers")
            self.figsize = (float(raw[0]), float(raw[1]))
            self.figsize_explicit = True
            return None
        if method == "suptitle" and call.args:
            title = self.text(call.args[0])
            primary = self.current_axes() if not self.axes else self.axes[0]
            primary.title = primary.title or title
            return None
        if method == "gca":
            return self.current_axes()
        _fail(call, f"the figure method {self.what(call)}")

    def twin(self, of: MplAxes, call: ast.Call) -> MplAxes:
        if self.axes and of is not self.axes[0]:
            _fail(call, "a twin of a twin axis")
        if self.twins:
            _fail(call, "more than one twin axis")
        self.current_axes()
        return self.new_axes(twin=True, node=call)

    def axes_call(self, axes: MplAxes, method: str, call: ast.Call) -> object:
        if method in _IGNORED_CALLS:
            return None
        if method in _PLOT_KINDS:
            self.plot(axes, _PLOT_KINDS[method], call)
            return None
        if method == "twinx":
            return self.twin(axes, call)
        if method in ("set_xlim", "set_ylim"):
            self.limits(axes.x if method == "set_xlim" else axes.y, call)
        elif method in ("invert_xaxis", "invert_yaxis"):
            axis = axes.x if method == "invert_xaxis" else axes.y
            axis.inverted = not axis.inverted
        elif method in ("set_xlabel", "set_ylabel", "set_title"):
            self.check_kwargs(call, frozenset({"loc", "pad", "labelpad"}))
            if len(call.args) != 1:
                _fail(call, f"the call {self.what(call)}")
            text = self.text(call.args[0]) or None
            if method == "set_title":
                axes.title = text
            else:
                (axes.x if method == "set_xlabel" else axes.y).label = text
        elif method in ("set_xscale", "set_yscale"):
            scale = self.text(call.args[0]) if len(call.args) == 1 else None
            if scale not in ("linear", "log"):
                _fail(call, f"the scale in {self.what(call)} (only linear and log)")
            (axes.x if method == "set_xscale" else axes.y).log = scale == "log"
        elif method in ("set_xticks", "set_yticks"):
            ticks = self.literal(call.args[0]) if len(call.args) == 1 else None
            if ticks not in ([], ()):
                _fail(call, f"setting tick positions in {self.what(call)} (only hiding them)")
            axis = axes.x if method == "set_xticks" else axes.y
            axis.ticks_hidden = axis.labels_hidden = True
        elif method == "tick_params":
            self.tick_params(axes, call)
        else:
            _fail(call, f"the call {self.what(call)}")
        return None

    def tick_params(self, axes: MplAxes, call: ast.Call) -> None:
        targets = {"labelleft", "left", "labelbottom", "bottom"}
        kwargs = self.check_kwargs(call, frozenset({*targets, "axis", "which", "length"}))
        for key, node in kwargs.items():
            if key not in targets:
                continue
            value = self.literal(node)
            if not isinstance(value, bool):
                _fail(call, f"`{key}=` that isn't True or False")
            axis = axes.y if key in ("labelleft", "left") else axes.x
            if key.startswith("label"):
                axis.labels_hidden = not value
            else:
                axis.ticks_hidden = not value

    def limits(self, axis: MplAxis, call: ast.Call) -> None:
        kwargs = self.check_kwargs(call, frozenset({"bottom", "top", "left", "right", "auto"}))
        lo_node = kwargs.get("bottom", kwargs.get("left"))
        hi_node = kwargs.get("top", kwargs.get("right"))
        if len(call.args) == 1:
            pair = self.literal(call.args[0])
            if not isinstance(pair, list | tuple) or len(pair) != 2:
                _fail(call, f"the limits in {self.what(call)}")
            values: list[float | None] = []
            for v in pair:
                if v is not None and (isinstance(v, bool) or not isinstance(v, int | float)):
                    _fail(call, f"the limits in {self.what(call)}")
                values.append(None if v is None else float(v))
            lo, hi = values
        elif len(call.args) == 2:
            lo, hi = (None if self.literal(a) is None else self.number(a) for a in call.args)
        else:
            lo = None if lo_node is None else self.number(lo_node)
            hi = None if hi_node is None else self.number(hi_node)
        if lo is None and hi is None:
            _fail(call, f"the call {self.what(call)} without limits")
        current = axis.limits or (None, None)
        axis.limits = (lo if lo is not None else current[0], hi if hi is not None else current[1])
        axis.explicit = True

    def comprehension(self, node: ast.ListComp) -> _Sizes:
        """``[k * v ** 2 for v in values]`` → the values, mapped by radius. Read, not run."""
        if len(node.generators) != 1:
            _fail(node, f"the comprehension {self.what(node)}")
        gen = node.generators[0]
        if gen.ifs or gen.is_async or not isinstance(gen.target, ast.Name):
            _fail(node, f"the comprehension {self.what(node)}")
        degree = _degree(node.elt, gen.target.id)
        if degree not in (1, 2):
            _fail(node, f"the comprehension {self.what(node)} (only k * v or k * v ** 2)")
        values = self.numbers(gen.iter, "comprehension input")
        return _Sizes(values, "area" if degree == 1 else "radius")

    def plot(self, axes: MplAxes, kind: SeriesKind, call: ast.Call) -> None:
        allowed = {"label"}
        if kind == "scatter":
            allowed |= {"s"}
        if kind == "pie":
            allowed |= {"labels", "normalize"}
        kwargs = self.check_kwargs(call, frozenset(allowed))
        label_node = kwargs.get("label")
        label = self.text(label_node) if label_node is not None else None
        args = list(call.args)

        if kind == "pie":
            if len(args) != 1:
                _fail(call, f"the pie call {self.what(call)}")
            if "normalize" in kwargs and self.literal(kwargs["normalize"]) is not True:
                _fail(call, "an unnormalized pie (`normalize=False`)")
            values = self.numbers(args[0], "pie values")
            if any(v < 0 for v in values) or sum(values) <= 0:
                _fail(call, "pie values that aren't positive")
            names: list[Scalar]
            if "labels" in kwargs:
                names = self.scalars(kwargs["labels"], "pie labels")
            else:
                names = [str(i) for i in range(len(values))]
            if len(names) != len(values):
                _fail(call, "pie labels that don't match the values")
            total = sum(values)
            axes.series.append(
                MplSeries("pie", [str(n) for n in names], [v / total * 100 for v in values])
            )
            return

        if kind == "line" and len(args) == 3:
            fmt = self.literal(args[2])
            if not isinstance(fmt, str):
                _fail(call, f"plotting several series in one call {self.what(call)}")
            args = args[:2]
        if kind == "line" and len(args) == 1:
            y = self.numbers(args[0], "plotted values")
            x: list[Scalar] = list(range(len(y)))
        elif len(args) == 2:
            x = self.scalars(args[0], "x values")
            y = self.numbers(args[1], "values")
        else:
            _fail(call, f"the call {self.what(call)} (expected x and y)")
        if len(x) != len(y):
            _fail(call, f"{self.what(call)}, whose x and y have different lengths")

        series = MplSeries(kind, x, y, label=label)
        if kind == "scatter" and "s" in kwargs:
            s_node = kwargs["s"]
            sizes: object
            if isinstance(s_node, ast.ListComp):
                sizes = self.comprehension(s_node)
            elif isinstance(s_node, ast.Name) and isinstance(self.literals.get(s_node.id), _Sizes):
                sizes = self.literals[s_node.id]
            else:
                sizes = self.literal(s_node)
            if isinstance(sizes, _Sizes):
                series.sizes, series.size_mapping = sizes.values, sizes.mapping
            elif isinstance(sizes, list | tuple):
                series.sizes = self.numbers(s_node, "marker sizes")
            elif not isinstance(sizes, int | float):
                _fail(call, f"the marker sizes in {self.what(call)}")
            if series.sizes is not None and len(series.sizes) != len(y):
                _fail(call, "marker sizes that don't match the points")
        axes.series.append(series)


def _degree(node: ast.expr, var: str) -> int | None:
    """The degree of ``node`` as a monomial in ``var`` with a positive constant factor."""
    if isinstance(node, ast.Name):
        return 1 if node.id == var else None
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
            return 0
        return None
    if isinstance(node, ast.BinOp):
        left, right = _degree(node.left, var), _degree(node.right, var)
        if isinstance(node.op, ast.Mult) and left is not None and right is not None:
            return left + right
        if isinstance(node.op, ast.Div) and left is not None and right == 0:
            return left
        if (
            isinstance(node.op, ast.Pow)
            and left is not None
            and isinstance(node.right, ast.Constant)
        ):
            exponent = node.right.value
            if isinstance(exponent, int) and not isinstance(exponent, bool) and 0 < exponent <= 4:
                return left * exponent
    return None


def parse_matplotlib(source: str, *, max_rows: int = DEFAULT_MAX_ROWS) -> AdapterResult:
    """Read a matplotlib script without executing it. Raises AdapterError if unsupported."""
    if not isinstance(source, str):
        raise AdapterError("invalid", "matplotlib input must be Python source code (a string)")
    if len(source) > MAX_SOURCE_CHARS:
        raise AdapterError(
            "unsupported", f"The code is over {MAX_SOURCE_CHARS:,} characters; {CLI_HINT}."
        )
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise AdapterError(
            "invalid",
            f"Python syntax error on line {exc.lineno}: {exc.msg}",
            path=f"line {exc.lineno}",
        ) from None
    except (ValueError, MemoryError, RecursionError) as exc:  # null bytes, absurd nesting
        raise AdapterError("invalid", f"The code can't be parsed: {type(exc).__name__}") from None
    chart = _Parser(source).run(tree)
    return build_spec(chart, max_rows=max_rows, source=SourceKind.MATPLOTLIB)


class MatplotlibStaticAdapter:
    kind = SourceKind.MATPLOTLIB

    def parse(self, source: object, *, max_rows: int = DEFAULT_MAX_ROWS) -> AdapterResult:
        if not isinstance(source, str):
            raise AdapterError("invalid", "matplotlib input must be Python source code (a string)")
        return parse_matplotlib(source, max_rows=max_rows)
