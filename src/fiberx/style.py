"""Look of the FiberX window: one stylesheet, channel chips, plate wells and plot axes."""

from matplotlib.axes import Axes
from matplotlib.colors import to_hex, to_rgb
from PyQt6.QtWidgets import QLabel, QWidget

ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
INK = "#111827"
TEXT = "#374151"
MUTED = "#6B7280"
LINE = "#E5E7EB"
FIELD = "#D1D5DB"
GRID = "#EEF0F3"
CANVAS = "#F4F5F7"
SUNKEN = "#F9FAFB"
STOP = "#DC2626"

PRIMARY = "primary"
STOP_VARIANT = "stop"

APP_QSS = f"""
QMainWindow, QWidget#central {{ background: {CANVAS}; }}
QWidget {{ font-family: "Microsoft YaHei UI", "PingFang SC", "Segoe UI"; font-size: 13px;
    color: {TEXT}; }}
QLabel {{ background: transparent; }}
QGroupBox, QFrame#card {{ background: white; border: 1px solid {LINE}; border-radius: 10px; }}
QGroupBox {{ margin-top: 0px; padding: 36px 10px 10px 10px; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left;
    left: 16px; top: 12px; font-size: 14px; font-weight: 600; color: {INK}; }}
QLineEdit {{ background: white; border: 1px solid {FIELD}; border-radius: 6px;
    padding: 3px 8px; min-height: 20px; selection-background-color: {ACCENT}; }}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled {{ background: #F3F4F6; color: #9CA3AF; }}
QPushButton {{ background: white; border: 1px solid {FIELD}; border-radius: 6px;
    padding: 5px 12px; min-height: 20px; color: {TEXT}; }}
QPushButton:hover {{ background: #F3F4F6; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton[variant="{PRIMARY}"] {{ background: {ACCENT}; border-color: {ACCENT};
    color: white; font-weight: 600; }}
QPushButton[variant="{PRIMARY}"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton[variant="{STOP_VARIANT}"] {{ color: {STOP}; border-color: #FECACA; }}
QPushButton[variant="{STOP_VARIANT}"]:hover {{ background: #FEF2F2; }}
QTabWidget::pane {{ background: white; border: 1px solid {LINE}; border-radius: 10px;
    top: -1px; }}
QTabBar::tab {{ background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 8px 18px; color: {MUTED}; font-size: 14px; font-weight: 500; }}
QTabBar::tab:selected {{ color: {ACCENT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {INK}; }}
QScrollArea {{ border: 1px solid {LINE}; border-radius: 8px; background: {SUNKEN}; }}
QScrollArea > QWidget > QWidget {{ background: {SUNKEN}; }}
QScrollBar:vertical {{ width: 8px; background: transparent; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {FIELD}; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QToolBar {{ background: transparent; border: none; spacing: 2px; }}
QToolButton {{ border: none; border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: #F3F4F6; }}
QSplitter::handle {{ background: transparent; }}
"""

WELL_QSS = f"""
QPushButton {{ background: white; border: 1.5px solid #CBD5E1; border-radius: 11px;
    padding: 0; min-height: 0; }}
QPushButton:hover {{ background: #EFF6FF; border-color: {ACCENT}; }}
QPushButton[selected="true"] {{ background: {ACCENT}; border-color: {ACCENT}; }}
"""

SMALL_BUTTON_QSS = "padding: 4px 6px; font-size: 12px;"


def channel_chip_qss(color) -> str:
    red, green, blue = (round(value * 255) for value in to_rgb(color))
    tint = f"rgba({red},{green},{blue},0.10)"
    edge = f"rgba({red},{green},{blue},0.45)"
    return f"""
    QPushButton {{ color: #9CA3AF; background: transparent; border: 1px solid {LINE};
        border-radius: 13px; padding: 0 10px; min-height: 0; font-weight: 600;
        font-size: 12px; }}
    QPushButton:checked {{ color: {to_hex(color)}; background: {tint}; border: 1px solid {edge}; }}
    """


def caption_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
    return label


def title_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {INK}; font-size: 14px; font-weight: 600;")
    return label


def channel_tag_label(channel_index: int, color) -> QLabel:
    label = QLabel(f"CH{channel_index + 1}")
    label.setStyleSheet(f"color: {to_hex(color)}; font-weight: 700; font-size: 12px;")
    return label


def set_variant(button: QWidget, variant: str) -> None:
    button.setProperty("variant", variant)


def refresh_style(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changes."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def style_axes(ax: Axes, xlabel: str, ylabel: str) -> None:
    fig = ax.figure
    fig.set_facecolor("white")
    fig.subplots_adjust(left=0.065, right=0.985, bottom=0.085, top=0.975)
    ax.set_facecolor("white")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(FIELD)
    ax.tick_params(colors=MUTED, labelsize=10, length=0, pad=6)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel(xlabel, color=TEXT, fontsize=11, labelpad=8)
    ax.set_ylabel(ylabel, color=TEXT, fontsize=11, labelpad=8)
