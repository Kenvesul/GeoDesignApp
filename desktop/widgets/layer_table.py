"""Editable table of level soil layers, used by the slope and wall pages."""
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from desktop.workers import cell_value


class LayerTable(QWidget):
    """Rows of name, γ, φ'k, c'k and bottom depth. A blank depth means the layer continues down."""

    def __init__(self, layers: list[dict]):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Layer", "γ", "φ'k (°)", "c'k", "z_bot (m)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(115)
        box.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, action in (("+ Add Layer", lambda: self.append()), ("- Remove", self.remove)):
            button = QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        box.addLayout(buttons)
        self.load(layers)

    def append(self, layer: dict | None = None) -> None:
        row = self.table.rowCount()
        layer = layer or {"gamma": 19.0, "phi_k": 25.0, "c_k": 10.0}
        bottom = layer.get("depth_bottom")
        self.table.insertRow(row)
        for column, value in enumerate((layer.get("soil_name", f"Layer {row + 1}"), layer.get("gamma", 19.0),
                                        layer.get("phi_k", 25.0), layer.get("c_k", 0.0),
                                        "" if bottom in (None, "", "inf") else bottom)):
            self.table.setItem(row, column, QTableWidgetItem(str(value)))

    def remove(self) -> None:
        if self.table.rowCount() > 1:
            row = self.table.currentRow()
            self.table.removeRow(row if row >= 0 else self.table.rowCount() - 1)

    def load(self, layers: list[dict]) -> None:
        self.table.setRowCount(0)
        for layer in layers:
            self.append(layer)

    def read(self) -> list[dict]:
        layers = []
        for row in range(self.table.rowCount()):
            name = self.table.item(row, 0)
            gamma, phi_k, c_k, bottom = (cell_value(self.table.item(row, column)) for column in range(1, 5))
            layers.append({"soil_name": name.text().strip() if name else f"Layer {row + 1}", "gamma": gamma,
                           "phi_k": phi_k, "c_k": c_k, "depth_bottom": None if bottom == "" else bottom})
        return layers
