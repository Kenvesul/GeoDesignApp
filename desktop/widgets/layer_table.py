"""Editable table of soil layers, used by the slope, wall and pile pages."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

LEVEL_LAYERS = {"soil_name": "Layer", "gamma": "γ", "phi_k": "φ'k (°)", "c_k": "c'k", "depth_bottom": "z_bot (m)"}


def cell_value(text: str):
    """A number when the text is one, otherwise the raw text for api.py to reject by name."""
    try:
        return float(text)
    except ValueError:
        return text


class LayerTable(QWidget):
    """One row for each layer. columns gives the heading of each value, and the first one is the name.

    A blank depth_bottom means that the layer continues down. Blank optional values are left out.
    """

    changed = Signal()
    removed = Signal()

    def __init__(self, columns: dict[str, str], layers: list[dict], new: dict, optional=(), help_texts={}):
        super().__init__()
        self.columns, self.new, self.optional = columns, new, optional
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(list(columns.values()))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for column, key in enumerate(columns):
            self.table.horizontalHeaderItem(column).setToolTip(help_texts.get(key, ""))
            if key == "soil_type":
                self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.table.setMinimumHeight(115)
        self.buttons = QHBoxLayout()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        box.addWidget(self.table)
        box.addLayout(self.buttons)
        self.add_button("+ Add Layer", self.add)
        self.add_button("- Remove", self.remove)
        self.load(layers)
        self.table.itemChanged.connect(self.changed)
        self.table.model().rowsInserted.connect(self.changed)
        self.table.model().rowsRemoved.connect(self.changed)

    def add_button(self, label: str, action) -> QPushButton:
        button = QPushButton(label)
        button.clicked.connect(lambda: action())
        self.buttons.addWidget(button)
        return button

    def add(self) -> None:
        self.append({next(iter(self.columns)): f"Layer {self.table.rowCount() + 1}", **self.new})

    def append(self, layer: dict) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, key in enumerate(self.columns):
            value = layer.get(key)
            if key == "soil_type":
                combo = QComboBox()
                for name in ("clay", "sand"):
                    combo.addItem(name, name)
                combo.setCurrentText(str(value).lower())
                combo.currentIndexChanged.connect(self.changed)
                self.table.setCellWidget(row, column, combo)
            else:
                blank = value is None or key == "depth_bottom" and value == "inf"
                self.table.setItem(row, column, QTableWidgetItem("" if blank else str(value)))

    def remove(self) -> None:
        if self.table.rowCount() > 1:
            row = self.table.currentRow()
            self.table.removeRow(row if row >= 0 else self.table.rowCount() - 1)
            self.removed.emit()

    def load(self, layers: list[dict]) -> None:
        self.table.setRowCount(0)
        for layer in layers:
            self.append(layer)

    def text(self, row: int, key: str) -> str:
        item = self.table.item(row, list(self.columns).index(key))
        return item.text().strip() if item else ""

    def read(self) -> list[dict]:
        layers = []
        for row in range(self.table.rowCount()):
            layer = {}
            for column, key in enumerate(self.columns):
                if key == "soil_type":
                    layer[key] = self.table.cellWidget(row, column).currentData()
                    continue
                text = self.text(row, key)
                if not text and key in self.optional:
                    continue
                layer[key] = text if column == 0 else None if key == "depth_bottom" and not text else cell_value(text)
            layers.append(layer)
        return layers
