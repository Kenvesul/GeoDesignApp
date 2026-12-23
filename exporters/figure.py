"""Matplotlib figures without pyplot. Pyplot keeps a global list of figures, and the app draws in several threads."""
import io

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure


def subplots(figsize, columns=1, **options):
    """Figure and its axes, like pyplot.subplots."""
    figure = Figure(figsize=figsize)
    FigureCanvasAgg(figure)
    return figure, figure.subplots(1, columns, **options)


def png(figure, dpi: int) -> io.BytesIO:
    """The figure as a PNG file in memory."""
    data = io.BytesIO()
    figure.savefig(data, format="png", dpi=dpi, bbox_inches="tight")
    data.seek(0)
    return data
