"""Render FiberX with simulated spectra and save screenshots of each plot tab."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PyQt6.QtWidgets import QApplication

from fiberx import app, style

OUT = Path(sys.argv[1])
PIXELS = 2048
WAVELENGTHS = np.linspace(340.0, 1020.0, PIXELS)
DIP_CENTERS = [560, 585, 610, 635, 660, 685, 710, 735]
DIP_WIDTH = 70.0
SAMPLES = 360
FLOW_STEPS = [("A1", "300", "PBS 基线"), ("A2", "600", "抗原 50 ug/mL"), ("A3", "300", "PBS 洗脱")]
RNG = np.random.default_rng(7)


def source(channel: int) -> np.ndarray:
    amplitude = 26_000 + 2_500 * channel
    return amplitude * np.exp(-(((WAVELENGTHS - 650) / 190) ** 2)) + 900


def shift_at(step: int, channel: int) -> float:
    """Binding-like response: association after sample 60, partial wash at 240."""
    gain = 5.0 + 1.4 * channel
    t = max(step - 60, 0)
    rise = gain * (1 - np.exp(-t / 45))
    if step > 240:
        rise -= 0.45 * gain * (1 - np.exp(-(step - 240) / 30))
    return rise


def sample_spectrum(step: int, channel: int) -> np.ndarray:
    center = DIP_CENTERS[channel] + shift_at(step, channel)
    dip = 1 - 0.38 / (1 + ((WAVELENGTHS - center) / (DIP_WIDTH / 2)) ** 2)
    noise = RNG.normal(0, 60, PIXELS)
    return source(channel) * dip + noise


class SimulatedSpectrometers:
    def __init__(self, **kwargs):
        self.connected_channel_indices = list(range(8))
        self.missing_channel_indices = []
        self.detected_device_count = 8
        self.devices = [
            SimpleNamespace(channel_number=c + 1, channel_index=c, serial_number=f"SIM{c + 1:03d}")
            for c in range(8)
        ]
        self.step = 0

    def generate_all_x(self):
        return [WAVELENGTHS.copy() for _ in range(8)]

    def generate_all_y(self):
        return [sample_spectrum(self.step, c) for c in range(8)]

    def set_integration_time(self, channel_index, integration_time_us):
        pass

    def close_spectrometers(self):
        pass


def main() -> None:
    qt = QApplication(sys.argv)
    qt.setStyleSheet(style.APP_QSS)
    with patch("fiberx.app.Controller3d"), patch("fiberx.app.Viberator"):
        window = app.App()
    for well, seconds, sample in FLOW_STEPS:
        window.add_textboxes(well, seconds, sample)
    window.resize(1920, 1080)
    window.show()
    qt.processEvents()

    with patch("fiberx.app.SignalGenerator", SimulatedSpectrometers):
        window.start_spec()
    window.pulse_spec()
    generator = window.signal_generator

    window.reference_spectra = [source(c) for c in range(8)]
    for step in range(SAMPLES):
        generator.step = step
        window.update_data_plot1()
        window.update_data_plot2()
        window.update_data()

    window.update_plot1()
    window.update_plot2()
    window.update_plot3()
    window.auto_rescale2()
    window.auto_rescale3()
    window.setFocus()

    for index, name in enumerate(["spectra", "normalized", "timeseries", "analysis"]):
        window.notebook.setCurrentIndex(index)
        for canvas in (window.canvas1, window.canvas2, window.canvas3):
            canvas.draw()
        qt.processEvents()
        window.grab().save(str(OUT / f"{name}.png"))
    window.close()


if __name__ == "__main__":
    main()
