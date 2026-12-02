from __future__ import annotations

import io

import matplotlib.image as mpimg
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtWidgets import QVBoxLayout, QWidget


class PlotCanvas(QWidget):
    """Interactive matplotlib canvas wrapper with zoom/pan/save toolbar."""

    def __init__(self, show_toolbar: bool = True):
        super().__init__()
        self.figure = Figure(figsize=(7, 4.8), dpi=110)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        if not show_toolbar:
            self.toolbar.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, 1)

        self.show_message("Run an analysis to view the engineering plot.")

    def show_message(self, message: str) -> None:
        self.figure.clear()
        self.figure.patch.set_facecolor("#ffffff")
        ax = self.figure.add_subplot(111)
        ax.text(
            0.5, 0.5, message,
            ha="center", va="center", fontsize=10, color="#475569", wrap=True,
        )
        ax.set_axis_off()
        self.figure.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)
        self.canvas.draw_idle()

    def show_png_bytes(self, png_bytes: bytes) -> None:
        self.figure.clear()
        self.figure.patch.set_facecolor("#ffffff")
        ax = self.figure.add_subplot(111)
        image = mpimg.imread(io.BytesIO(png_bytes), format="png")
        ax.imshow(image, interpolation="antialiased")
        ax.set_axis_off()
        self.figure.subplots_adjust(left=0.0, right=1.0, top=1.0, bottom=0.0)
        self.canvas.draw_idle()
