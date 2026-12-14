import sys
import time
from functools import partial

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.lines import Line2D
from PyQt6.QtCore import QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from scipy.ndimage import gaussian_filter1d

from fiberx import style
from fiberx.controller3d import Controller3d
from fiberx.file_io import make_report_file_name, make_result_file_name
from fiberx.result_analysis import analysis
from fiberx.spectrometer import DEVICE_COUNT, SeaSdkError, SignalGenerator
from fiberx.viberator import Viberator

LEFT_COLUMN_MIN_WIDTH = 440
VIBERATOR_CARD_HEIGHT = 200
SPECTROMETER_CARD_HEIGHT = 248
PLATE_CARD_HEIGHT = 286
PLATE_ROWS = "ABCDEFGH"
PLATE_COLUMNS = 12
WELL_SIZE = 22
CHANNELS_PER_ROW = 4
SMALL_FIELD_WIDTH = 48
FLOW_FIELD_WIDTH = 52
CHANNEL_CHIP_SIZE = (78, 26)
AUTO_BUTTON_WIDTH = 84
TOOLBAR_HEIGHT = 34
TOOLBAR_ICON_SIZE = 18


def _make_channel_toggle_button(channel_index, color):
    button = QPushButton(f"●  CH{channel_index + 1}")
    button.setCheckable(True)
    button.setChecked(True)
    button.setFixedSize(*CHANNEL_CHIP_SIZE)
    button.setStyleSheet(style.channel_chip_qss(color))
    return button


class ViberatorWindow:
    def __init__(self):
        super().__init__()
        self.speed = 300
        self.temperature = 37.00
        self.viberator = Viberator(speed=self.speed, temperature=self.temperature)

    def build_viberator_block(self):
        viber_frame = QGroupBox("振动台控制")
        viber_frame.setFixedHeight(VIBERATOR_CARD_HEIGHT)
        setup_layout = QGridLayout(viber_frame)

        input_frame = QWidget()
        input_layout = QGridLayout(input_frame)
        input_layout.setContentsMargins(6, 0, 6, 0)

        label_int_time = QLabel("温度(°C):")
        input_layout.addWidget(label_int_time, 0, 0)

        self.temp_entry = QLineEdit()
        self.temp_entry.setText(str(self.temperature))
        input_layout.addWidget(self.temp_entry, 0, 1)

        label_speed_time = QLabel("转速(转/秒):")
        input_layout.addWidget(label_speed_time, 0, 2)

        self.speed_entry = QLineEdit()
        self.speed_entry.setText(str(self.speed))
        input_layout.addWidget(self.speed_entry, 0, 3)

        self.open_button = QPushButton("打开夹手")
        self.open_button.clicked.connect(self.open_clip)
        input_layout.addWidget(self.open_button, 1, 0, 1, 2)

        self.close_button = QPushButton("关闭夹手")
        self.close_button.clicked.connect(self.close_clip)
        input_layout.addWidget(self.close_button, 1, 2, 1, 2)

        self.start_viber_button = QPushButton("开始振动")
        self.start_viber_button.clicked.connect(self.start_viberation)
        input_layout.addWidget(self.start_viber_button, 2, 0, 1, 2)

        self.pulse_viber_button = QPushButton("暂停振动")
        style.set_variant(self.pulse_viber_button, style.STOP_VARIANT)
        self.pulse_viber_button.clicked.connect(self.stop_viberation)
        input_layout.addWidget(self.pulse_viber_button, 2, 2, 1, 2)

        input_layout.setColumnStretch(0, 1)
        input_layout.setColumnStretch(1, 1)
        input_layout.setColumnStretch(2, 1)
        input_layout.setColumnStretch(3, 1)
        input_layout.setRowStretch(0, 1)
        input_layout.setRowStretch(1, 1)
        input_layout.setRowStretch(2, 1)

        setup_layout.addWidget(input_frame)
        self.layout.addWidget(viber_frame, 0, 0)

    def open_clip(self):
        self.viberator.open_clip()

    def close_clip(self):
        self.viberator.close_clip()

    def start_viberation(self):
        temperature = float(self.temp_entry.text())
        speed = int(self.speed_entry.text())
        self.viberator.close_serial()
        self.viberator = Viberator(speed=speed, temperature=temperature)
        self.viberator.start_viberation()

    def stop_viberation(self):
        self.viberator.stop_viberation()


class SpectrometerControlWindow:
    def __init__(self):
        super().__init__()
        self.integration_times_ms = [40] * DEVICE_COUNT
        self.sample_interval_ms = 200
        self.signal_generator = None
        self.int_timer = None
        self.sample_timer = None
        self.active_flow_duration = 0
        self.active_channel_indices = []
        self.wavelengths = []
        self.spectra = []

        self.data_folder = "data"
        self.project_folder = "project"
        self.project_folderpath = f"{self.data_folder}/{self.project_folder}"

    def build_spec_block(self):
        setup_frame = QGroupBox("光谱仪控制")
        setup_frame.setFixedHeight(SPECTROMETER_CARD_HEIGHT)
        setup_layout = QGridLayout(setup_frame)

        input_frame = QWidget()
        input_layout = QGridLayout(input_frame)
        input_layout.setContentsMargins(6, 0, 6, 0)
        input_layout.setHorizontalSpacing(6)
        input_layout.setVerticalSpacing(8)
        caption = style.caption_label("积分时间 (ms)")
        input_layout.addWidget(caption, 0, 0, 1, 2 * CHANNELS_PER_ROW)

        colors = plt.get_cmap("tab10").colors
        self.int_entries = []
        for channel_index, integration_time_ms in enumerate(self.integration_times_ms):
            row = 1 + channel_index // CHANNELS_PER_ROW
            column = (channel_index % CHANNELS_PER_ROW) * 2
            tag = style.channel_tag_label(channel_index, colors[channel_index])
            entry = QLineEdit(str(integration_time_ms))
            entry.setFixedWidth(SMALL_FIELD_WIDTH)
            input_layout.addWidget(tag, row, column)
            input_layout.addWidget(entry, row, column + 1)
            self.int_entries.append(entry)

        sample_row = 1 + DEVICE_COUNT // CHANNELS_PER_ROW
        input_layout.addWidget(style.caption_label("采样间隔 (ms)"), sample_row, 0, 1, 3)

        self.sample_interval_entry = QLineEdit()
        self.sample_interval_entry.setText(str(self.sample_interval_ms))
        self.sample_interval_entry.setFixedWidth(SMALL_FIELD_WIDTH)
        input_layout.addWidget(self.sample_interval_entry, sample_row, 3)

        button_frame = QWidget()
        button_layout = QGridLayout(button_frame)
        button_layout.setContentsMargins(6, 0, 6, 0)

        self.start_button = QPushButton("打开光谱仪")
        style.set_variant(self.start_button, style.PRIMARY)
        self.start_button.clicked.connect(self.start_all)
        button_layout.addWidget(self.start_button, 0, 0)

        self.stop_button = QPushButton("暂停光谱仪")
        style.set_variant(self.stop_button, style.STOP_VARIANT)
        self.stop_button.clicked.connect(self.pulse_spec)
        button_layout.addWidget(self.stop_button, 0, 1)

        setup_layout.addWidget(input_frame)
        setup_layout.addWidget(button_frame)

        self.layout.addWidget(setup_frame, 1, 0)

    def start_spec(self):
        try:
            integration_times_ms, sample_time_ms = self._read_spectrometer_settings()
        except ValueError as exc:
            QMessageBox.warning(self, "参数错误", str(exc))
            return

        try:
            if self.signal_generator is None:
                self.signal_generator = SignalGenerator(
                    device_count=DEVICE_COUNT,
                    integration_times=[value * 1000 for value in integration_times_ms],
                    allow_missing=True,
                )
                self.active_channel_indices = self.signal_generator.connected_channel_indices
                self.wavelengths = self.signal_generator.generate_all_x()
                self._update_spectrum_labels()
            else:
                for device in self.signal_generator.devices:
                    channel_index = device.channel_index
                    self.signal_generator.set_integration_time(
                        channel_index,
                        integration_times_ms[channel_index] * 1000,
                    )

            self.integration_times_ms = integration_times_ms
            self.sample_interval_ms = sample_time_ms
            self.update_data_plot1()
            self.update_plot1()
            self._rescale_spectrum_plot()
        except (OSError, RuntimeError, SeaSdkError, TimeoutError) as exc:
            self._show_spectrometer_error(exc)
            return

        if self.int_timer is None:
            self.int_timer = QTimer(self)
            self.int_timer.timeout.connect(self.update_plot12)
        self.int_timer.start(self.sample_interval_ms)

    def update_plot12(self):
        try:
            self.update_data_plot1()
        except (RuntimeError, SeaSdkError, TimeoutError) as exc:
            self._show_spectrometer_error(exc)
            return

        current_idx = int(self.notebook.currentIndex()) + 1
        if current_idx == 1:
            self.update_plot1()

    def update_data_plot1(self):
        if self.signal_generator is None:
            raise RuntimeError("光谱仪尚未打开")

        self.spectra = self.signal_generator.generate_all_y()

    def update_plot1(self):
        for device, wavelengths, spectrum in zip(
            self.signal_generator.devices,
            self.wavelengths,
            self.spectra,
            strict=True,
        ):
            self.plot1_lines[device.channel_index].set_data(wavelengths, spectrum)
        self.canvas1.draw_idle()

    def pulse_spec(self):
        if self.int_timer is not None:
            self.int_timer.stop()
        if self.sample_timer is not None:
            self.sample_timer.stop()

    def start_all(self):
        self.start_spec()

    def _read_spectrometer_settings(self):
        integration_times_ms = [int(entry.text()) for entry in self.int_entries]
        sample_time_ms = int(self.sample_interval_entry.text())
        if any(value <= 0 for value in integration_times_ms):
            raise ValueError("所有积分时间必须大于 0 ms。")
        if sample_time_ms <= 0:
            raise ValueError("采样间隔必须大于 0 ms。")
        return integration_times_ms, sample_time_ms

    def _update_spectrum_labels(self):
        connected_channels = set(self.active_channel_indices)
        for channel_index in range(DEVICE_COUNT):
            channel_label = f"Channel {channel_index + 1}"
            self.plot1_lines[channel_index].set_label(channel_label)
            self.plot2_lines[channel_index].set_label(channel_label)
            self.plot3_smoothed_lines[channel_index].set_label(channel_label)
            is_connected = channel_index in connected_channels
            self.int_entries[channel_index].setEnabled(is_connected)
            for buttons in (
                self.plot1_channel_buttons,
                self.plot2_channel_buttons,
                self.plot3_channel_buttons,
            ):
                button = buttons[channel_index]
                button.setEnabled(is_connected)
                button.setChecked(is_connected)
                button.setToolTip("" if is_connected else "Spectrometer not connected")

    def _show_spectrometer_error(self, error):
        self.pulse_spec()
        if self.signal_generator is not None:
            self.signal_generator.close_spectrometers()
            self.signal_generator = None
        QMessageBox.critical(self, "光谱仪错误", str(error))


class FlowThread(QThread):
    send_signal = pyqtSignal(int)

    def __init__(self, path, controller, parent=None):
        super().__init__(parent)
        self.path = path
        self.controller = controller
        self.running = True

    def run(self):
        for label, t in self.path:
            if not self.running:
                print("Stop flow.")
                break
            self.controller.move_to_standby_point(label=label)
            time.sleep(5)
            self.controller.start_detect(label=label)
            time.sleep(1)
            self.send_signal.emit(t)
            time.sleep(t + 0.6)
            self.send_signal.emit(0)
            time.sleep(1)
            self.controller.finish_detect(label=label)
            time.sleep(1)
        self.send_signal.emit(-1)
        self.controller.move_to_start_point()

    def stop(self):
        self.running = False


class ControllerWindows:
    FFT_BAND = (450, 850)
    FFT_UPSAMPLE = 16

    def __init__(self):
        super().__init__()
        self.controller = Controller3d()
        self.controller.move_to_start_point()

        self.left_position = 700
        self.right_position = 900
        self.position = 700
        self.scale_factor_x = 50
        self.inited_plots = False
        self.n_sample = 0
        self.init_data()

    def init_data(self):
        self.break_idx_list = []
        self.all_paths = []

        self.times = []
        self.reference_spectra = []
        self.normalized_spectra = []
        self.current_centroids = [None] * DEVICE_COUNT
        self.centroids = [[] for _ in range(DEVICE_COUNT)]
        self.smoothed_centroids = [[] for _ in range(DEVICE_COUNT)]
        self.raw_minima = [[] for _ in range(DEVICE_COUNT)]
        self.fft_references = []
        self.fft_reference_ready = False

        self.result_filepath = None

    def build_channel_block(self):
        self.plate_frame = QFrame()
        self.plate_frame.setObjectName("card")
        self.plate_frame.setFixedHeight(PLATE_CARD_HEIGHT)
        layout = QGridLayout(self.plate_frame)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setHorizontalSpacing(5)
        layout.setVerticalSpacing(3)
        center = Qt.AlignmentFlag.AlignCenter

        layout.addWidget(style.title_label("孔板"), 0, 0, 1, 4)
        hint = style.caption_label("点击孔位加入流程")
        layout.addWidget(hint, 0, 4, 1, PLATE_COLUMNS - 3, Qt.AlignmentFlag.AlignRight)
        for column in range(PLATE_COLUMNS):
            layout.addWidget(style.caption_label(str(column + 1)), 1, column + 1, center)

        self.well_buttons = {}
        for row, row_label in enumerate(PLATE_ROWS):
            layout.addWidget(style.caption_label(row_label), row + 2, 0, center)
            for column in range(PLATE_COLUMNS):
                well = f"{row_label}{column + 1}"
                button = self._make_well_button(well)
                layout.addWidget(button, row + 2, column + 1, center)
                self.well_buttons[well] = button

        self.layout.addWidget(self.plate_frame, 2, 0)

    def _make_well_button(self, well):
        button = QPushButton()
        button.setToolTip(well)
        button.setFixedSize(WELL_SIZE, WELL_SIZE)
        button.setStyleSheet(style.WELL_QSS)
        button.clicked.connect(lambda _, label=well: self.add_textboxes(label))
        return button

    def _mark_well(self, well, selected):
        button = self.well_buttons.get(str(well))
        if button is None:
            return
        button.setProperty("selected", selected)
        style.refresh_style(button)

    def build_flow_block(self):
        self.flow_frame = QGroupBox("3D流程控制")
        self.flow_layout = QGridLayout(self.flow_frame)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        self.scrollable_frame = QWidget()
        self.scrollable_layout = QVBoxLayout(self.scrollable_frame)
        self.inner_layout = QGridLayout()
        self.inner_layout.setHorizontalSpacing(6)
        self.inner_layout.setVerticalSpacing(6)
        self.inner_layout.setColumnStretch(5, 1)
        scroll_area.setWidget(self.scrollable_frame)
        self.flow_layout.addWidget(scroll_area, 0, 0, 1, 4)
        self.scrollable_layout.addLayout(self.inner_layout)

        self.start_flow_button = QPushButton("开始测试")
        style.set_variant(self.start_flow_button, style.PRIMARY)
        self.start_flow_button.clicked.connect(self.start_flow)
        self.flow_layout.addWidget(self.start_flow_button, 1, 0, 1, 2)

        self.stop_flow_button = QPushButton("停止测试")
        style.set_variant(self.stop_flow_button, style.STOP_VARIANT)
        self.stop_flow_button.clicked.connect(self.stop_flow)
        self.flow_layout.addWidget(self.stop_flow_button, 1, 2, 1, 2)

        self.import_path_button = QPushButton("导入路径")
        self.import_path_button.clicked.connect(self.import_path)

        self.clear_flow_button = QPushButton("清除路径")
        self.clear_flow_button.clicked.connect(self.clear_textboxes)

        self.export_data_button = QPushButton("导出数据")
        self.export_data_button.clicked.connect(self.save_results)

        self.back_to_origin_button = QPushButton("回到原点")
        self.back_to_origin_button.clicked.connect(self.back_to_origin)

        secondary_buttons = (
            self.import_path_button,
            self.clear_flow_button,
            self.export_data_button,
            self.back_to_origin_button,
        )
        for column, button in enumerate(secondary_buttons):
            button.setStyleSheet(style.SMALL_BUTTON_QSS)
            self.flow_layout.addWidget(button, 2, column)

        self.layout.addWidget(self.flow_frame, 3, 0)

    def add_textboxes(self, label_text, time_text="50", sample_text=""):
        self.record_counter += 1

        label1 = QLabel(str(self.record_counter))
        label1.setStyleSheet(f"color: {style.MUTED}; font-weight: 600;")
        textbox1 = QLineEdit(self)
        textbox1.setText(f"{label_text}")
        textbox1.setFixedWidth(FLOW_FIELD_WIDTH)

        label2 = QLabel("时间(s)")
        textbox2 = QLineEdit(self)
        textbox2.setText(str(time_text))
        textbox2.setFixedWidth(FLOW_FIELD_WIDTH)

        label3 = QLabel("样品")
        textbox3 = QLineEdit(self)
        textbox3.setText(str(sample_text))

        textbox1.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._mark_well(label_text, True)

        self.inner_layout.addWidget(label1, self.record_counter - 1, 0)
        self.inner_layout.addWidget(textbox1, self.record_counter - 1, 1)
        self.inner_layout.addWidget(label2, self.record_counter - 1, 2)
        self.inner_layout.addWidget(textbox2, self.record_counter - 1, 3)
        self.inner_layout.addWidget(label3, self.record_counter - 1, 4)
        self.inner_layout.addWidget(textbox3, self.record_counter - 1, 5)

    def clear_textboxes(self):
        for i in range(self.inner_layout.count()):
            self.inner_layout.itemAt(i).widget().deleteLater()
        self.record_counter = 0
        for well in self.well_buttons:
            self._mark_well(well, False)

    def import_path(self):
        file, _ = QFileDialog.getOpenFileName(self, "导入路径", "", "Excel 文件 (*.xlsx *.xls)")
        if not file:
            return
        try:
            df = pd.read_excel(file)
            for _, row in df.iterrows():
                self.add_textboxes(row["位置"], int(row["时间"]), row["样品名称"])
        except Exception:
            QMessageBox.warning(
                self,
                "导入失败",
                "无法读取路径文件：请使用模板并检查列名（位置、时间、样品名称）与数据格式。",
            )

    def get_all_inputs(self):
        inputs = []
        for i in range(self.inner_layout.count()):
            widget = self.inner_layout.itemAt(i).widget()
            if isinstance(widget, QLineEdit):
                inputs.append(widget.text())
        return inputs

    def build_path(self, inputs):
        path = []
        for i in range(0, len(inputs), 3):
            path.append((inputs[i], int(inputs[i + 1])))
        return path

    def start_flow(self):
        if (
            self.signal_generator is None
            or not self.spectra
            or len(self.spectra) != self.signal_generator.detected_device_count
        ):
            QMessageBox.warning(self, "光谱仪错误", "请先打开至少一台光谱仪。")
            return

        self.reference_spectra = [spectrum.copy() for spectrum in self.spectra]
        self.fft_reference_ready = False
        texts = self.get_all_inputs()
        self.path = self.build_path(texts)
        self.all_paths += self.path

        self.flow_thread = FlowThread(
            path=self.path,
            controller=self.controller,
        )
        self.flow_thread.send_signal.connect(self.start_absorb)
        self.flow_thread.start()

    def stop_flow(self):
        self.flow_thread.stop()
        self._finish_flow_sampling()

    def back_to_origin(self):
        self.controller.zero_xyz()

    @staticmethod
    def find_minimum(y):
        min_index = np.argmin(y)
        return min_index

    @staticmethod
    def find_centroid(x, y):
        return ControllerWindows._weighted_centroid(
            np.asarray(x),
            np.asarray(y),
        )

    def start_absorb(self, signal):
        self.sample_interval_ms = int(self.sample_interval_entry.text())
        if signal > 0:
            if self.int_timer is not None:
                self.int_timer.stop()
            self.fft_reference_ready = False
            self.active_flow_duration = signal
            break_idx = self.n_sample
            self.break_idx_list.append(break_idx)
            if self.sample_timer is None:
                self.sample_timer = QTimer(self)
                self.sample_timer.timeout.connect(self._update_active_flow)
            self.sample_timer.start(self.sample_interval_ms)
        elif signal == 0:
            self._finish_flow_sampling()
        elif signal == -1:
            self._finish_flow_sampling()

    def _update_active_flow(self):
        self.update_plots(self.active_flow_duration)

    def _finish_flow_sampling(self):
        self.active_flow_duration = 0
        if self.sample_timer is not None:
            self.sample_timer.stop()
        if self.int_timer is not None and self.signal_generator is not None:
            self.int_timer.start(self.sample_interval_ms)

    @staticmethod
    def _weighted_centroid(x, y, window_size=25):
        idx_min = np.argmin(y)
        start = max(0, idx_min - window_size)
        end = min(len(y), idx_min + window_size + 1)
        x_win, y_win = x[start:end], y[start:end]
        weights = np.maximum(np.max(y_win) - y_win, 0)
        total_weight = np.sum(weights)
        if total_weight == 0:
            return float(x[idx_min])
        return float(np.sum(x_win * weights) / total_weight)

    def prepare_fft_reference(self):
        self.fft_references = []
        for wavelengths, normalized_spectrum in zip(
            self.wavelengths,
            self.normalized_spectra,
            strict=True,
        ):
            mask = (wavelengths >= self.FFT_BAND[0]) & (wavelengths <= self.FFT_BAND[1])
            band_wavelengths = wavelengths[mask]
            reference = normalized_spectrum[mask]
            anchor_index = int(np.argmin(reference))
            self.fft_references.append(
                {
                    "mask": mask,
                    "n": len(reference),
                    "wavelengths": band_wavelengths,
                    "anchor_index": anchor_index,
                    "frequency_reference": np.fft.rfft(reference - reference.mean()),
                    "anchor": float(band_wavelengths[anchor_index]),
                }
            )

    def raw_minimum(self, channel_index, normalized_spectrum):
        reference = self.fft_references[channel_index]
        masked_spectrum = normalized_spectrum[reference["mask"]]
        return float(reference["wavelengths"][np.argmin(masked_spectrum)])

    def fft_shift(self, channel_index, normalized_spectrum):
        reference = self.fft_references[channel_index]
        spectrum = normalized_spectrum[reference["mask"]]
        cross = np.conj(reference["frequency_reference"]) * np.fft.rfft(spectrum - spectrum.mean())
        length = reference["n"] * self.FFT_UPSAMPLE
        pad = np.zeros(length // 2 + 1, dtype=complex)
        pad[: len(cross)] = cross
        cc = np.fft.irfft(pad, n=length)
        peak = int(np.argmax(cc))
        c0, c1, c2 = cc[(peak - 1) % length], cc[peak], cc[(peak + 1) % length]
        denom = c0 - 2 * c1 + c2
        lag = peak + (0.5 * (c0 - c2) / denom if denom else 0.0)
        if lag > length / 2:
            lag -= length

        lag_pixels = lag / self.FFT_UPSAMPLE
        shifted_index = np.clip(
            reference["anchor_index"] + lag_pixels,
            0,
            reference["n"] - 1,
        )
        shifted_wavelength = np.interp(
            shifted_index,
            np.arange(reference["n"]),
            reference["wavelengths"],
        )
        return float(shifted_wavelength - reference["anchor"])

    def update_plot2(self):
        for device, wavelengths, normalized_spectrum in zip(
            self.signal_generator.devices,
            self.wavelengths,
            self.normalized_spectra,
            strict=True,
        ):
            self.plot2_lines[device.channel_index].set_data(
                wavelengths,
                normalized_spectrum,
            )
        for channel_index in self.active_channel_indices:
            centroid_line = self.plot2_centroid_lines[channel_index]
            centroid = self.current_centroids[channel_index]
            if centroid is not None:
                centroid_line.set_xdata([centroid, centroid])
        self.canvas2.draw_idle()

    def update_plot3(self):
        xmin, xmax = self.ax3.get_xlim()
        if self.times[-1] >= xmax:
            new_xmax = self.times[-1] + self.scale_factor_x
            self.ax3.set_xlim(xmin, new_xmax)

        for channel_index in self.active_channel_indices:
            self.plot3_centroid_lines[channel_index].set_data(
                self.times,
                self.centroids[channel_index],
            )
            self.plot3_smoothed_lines[channel_index].set_data(
                self.times,
                self.smoothed_centroids[channel_index],
            )
            self.plot3_minimum_lines[channel_index].set_data(
                self.times,
                self.raw_minima[channel_index],
            )
        self.canvas3.draw_idle()

    def update_data_plot2(self):
        self.normalized_spectra = []
        for spectrum, reference in zip(
            self.spectra,
            self.reference_spectra,
            strict=True,
        ):
            ratio = np.divide(
                spectrum,
                reference,
                out=np.ones_like(spectrum, dtype=float),
                where=reference != 0,
            )
            self.normalized_spectra.append(gaussian_filter1d(np.abs(ratio) * 100, sigma=50))

    @staticmethod
    def hybrid_smooth(data, sigma, residual_scale=0.2):
        trend = gaussian_filter1d(data, sigma=sigma)
        residuals = data - trend
        return trend + residual_scale * residuals

    def update_data(self):
        if not self.fft_reference_ready:
            self.prepare_fft_reference()
            self.fft_reference_ready = True

        for device_index, (channel_index, normalized_spectrum) in enumerate(
            zip(
                self.active_channel_indices,
                self.normalized_spectra,
                strict=True,
            )
        ):
            reference = self.fft_references[device_index]
            centroid = reference["anchor"] + self.fft_shift(
                device_index,
                normalized_spectrum,
            )
            self.current_centroids[channel_index] = centroid
            self.centroids[channel_index].append(centroid)
            self.raw_minima[channel_index].append(
                self.raw_minimum(device_index, normalized_spectrum)
            )
            self.smoothed_centroids[channel_index] = list(
                self.hybrid_smooth(
                    np.asarray(self.centroids[channel_index]),
                    sigma=5,
                )
            )

        sample_count = len(self.centroids[self.active_channel_indices[0]])
        self.times = [index * self.sample_interval_ms / 1000 for index in range(sample_count)]

    def update_plots(self, signal):
        try:
            self.update_data_plot1()
            self.update_data_plot2()
            collect_samples = int(signal * 1000 / self.sample_interval_ms)
            if collect_samples > self.n_sample - self.break_idx_list[-1]:
                self.n_sample += 1
                self.update_data()

            if not self.inited_plots:
                self.auto_rescale2()
                self.auto_rescale3()
                self.inited_plots = True

            current_idx = int(self.notebook.currentIndex()) + 1
            if current_idx == 1:
                self.update_plot1()
            elif current_idx == 2:
                self.update_plot2()
            elif current_idx == 3:
                self.update_plot3()

        except ValueError:
            pass
        except IndexError:
            pass
        except (RuntimeError, SeaSdkError, TimeoutError) as exc:
            self._show_spectrometer_error(exc)

    def make_label_column(self):
        labels = [label for label, _ in self.all_paths]
        n_labels = [
            self.break_idx_list[i + 1] - self.break_idx_list[i]
            for i in range(len(self.break_idx_list) - 1)
        ]
        sample_count = len(self.centroids[self.active_channel_indices[0]])
        n_labels.append(sample_count - self.break_idx_list[-1])
        label_column = []
        for label, n in zip(labels, n_labels, strict=False):
            label_column += [label] * n
        return label_column

    @staticmethod
    def make_next_labels(labels):
        next_labels = []
        for label in labels:
            next_labels.append(chr(ord(label[0]) + 1) + label[1:])
        return next_labels

    def save_ref_sheet(self, writer):
        data = {}
        for device, wavelengths, reference_spectrum in zip(
            self.signal_generator.devices,
            self.wavelengths,
            self.reference_spectra,
            strict=True,
        ):
            channel_index = device.channel_number
            data[f"波长{channel_index}"] = wavelengths
            data[f"光强{channel_index}"] = reference_spectrum
        df_ref = pd.DataFrame(data)
        df_ref.to_excel(writer, sheet_name="参考光谱", index=False)

    def save_normalized_sheet(self, writer):
        data = {}
        for device, wavelengths, normalized_spectrum in zip(
            self.signal_generator.devices,
            self.wavelengths,
            self.normalized_spectra,
            strict=True,
        ):
            channel_index = device.channel_number
            data[f"波长{channel_index}"] = wavelengths
            data[f"归一化{channel_index}"] = normalized_spectrum
        df_ab = pd.DataFrame(data)
        df_ab.to_excel(writer, sheet_name="归一化", index=False)

    def save_time_sheet(self, writer):
        labels = self.make_label_column()
        channel_frames = []
        for device in self.signal_generator.devices:
            channel_index = device.channel_index
            channel_labels = self._offset_labels(labels, channel_index)
            channel_frames.append(
                pd.DataFrame(
                    {
                        "时间": self.times,
                        "质心位置": self.centroids[channel_index],
                        "平滑质心": self.smoothed_centroids[channel_index],
                        "raw最小值": self.raw_minima[channel_index],
                        "孔位": channel_labels,
                        "通道": channel_index + 1,
                        "设备序列号": device.serial_number,
                    }
                )
            )
        df_time = pd.concat(channel_frames, ignore_index=True)
        df_time.to_excel(writer, sheet_name="时序", index=False)

    @staticmethod
    def _offset_labels(labels, row_offset):
        return [chr(ord(label[0]) + row_offset) + label[1:] for label in labels]

    def save_results(self):
        result_filename = make_result_file_name()
        result_filepath = f"{self.project_folderpath}/{result_filename}"
        print(f"Save results to {result_filepath}")
        with pd.ExcelWriter(path=result_filepath) as writer:
            self.save_ref_sheet(writer)
            self.save_normalized_sheet(writer)
            self.save_time_sheet(writer)


class SpectrometerTab1:
    def __init__(self):
        super().__init__()
        pass

    def on_scroll(self):
        pass

    def build_tab1(self):
        tab1 = QWidget()
        self.notebook.addTab(tab1, "光谱")
        tab1_layout = QGridLayout(tab1)

        plot_frame = QFrame(tab1)
        plot_frame_layout = QVBoxLayout(plot_frame)
        plot_frame.setLayout(plot_frame_layout)
        tab1_layout.addWidget(plot_frame, 0, 0, 3, 3)

        fig1, self.ax1 = plt.subplots()
        style.style_axes(self.ax1, "Wavelength (nm)", "Intensity (counts)")
        colors = plt.get_cmap("tab10").colors
        self.plot1_lines = []
        for channel_index in range(DEVICE_COUNT):
            (line,) = self.ax1.plot(
                [],
                [],
                color=colors[channel_index],
                linestyle="-",
                linewidth=1,
                label=f"Channel {channel_index + 1}",
            )
            self.plot1_lines.append(line)

        self.canvas1 = FigureCanvas(fig1)
        plot_frame_layout.addWidget(self.canvas1)
        self.canvas1.mpl_connect("scroll_event", self.on_scroll)

        channel_button_layout = QHBoxLayout()
        channel_button_layout.addStretch()
        self.plot1_channel_buttons = []
        for channel_index in range(DEVICE_COUNT):
            button = _make_channel_toggle_button(
                channel_index,
                colors[channel_index],
            )
            button.toggled.connect(partial(self._set_spectrum_channel_visible, channel_index))
            channel_button_layout.addWidget(button)
            self.plot1_channel_buttons.append(button)
        channel_button_layout.addStretch()
        plot_frame_layout.addLayout(channel_button_layout)

        auto_button = QPushButton("自适应")
        auto_button.setFixedWidth(AUTO_BUTTON_WIDTH)
        auto_button.clicked.connect(self.auto_rescale1)
        tab1_layout.addWidget(auto_button, 3, 0)

        toolbar = NavigationToolbar(self.canvas1, plot_frame)
        toolbar.setFixedHeight(TOOLBAR_HEIGHT)
        toolbar.setIconSize(QSize(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE))
        tab1_layout.addWidget(toolbar, 3, 1, 1, 1)

    def auto_rescale1(self):
        try:
            self._rescale_spectrum_plot()
        except (AttributeError, ValueError):
            QMessageBox.warning(self, "数据错误：", "请打开光谱仪。")

    def _rescale_spectrum_plot(self):
        wavelengths = np.concatenate(self.wavelengths)
        spectra = np.concatenate(self.spectra)
        wavelength_margin = max(float(np.ptp(wavelengths)) * 0.02, 1.0)
        intensity_margin = max(float(np.ptp(spectra)) * 0.1, 1.0)
        self.ax1.set_xlim(
            float(np.min(wavelengths)) - wavelength_margin,
            float(np.max(wavelengths)) + wavelength_margin,
        )
        self.ax1.set_ylim(
            float(np.min(spectra)) - intensity_margin,
            float(np.max(spectra)) + intensity_margin,
        )
        self.canvas1.draw_idle()

    def _set_spectrum_channel_visible(self, channel_index, visible):
        self.plot1_lines[channel_index].set_visible(visible)
        self.canvas1.draw_idle()


class SpectrometerTab2:
    def __init__(self):
        super().__init__()

    def build_tab2(self):
        tab2 = QWidget()
        self.notebook.addTab(tab2, "归一化")
        tab2_layout = QGridLayout(tab2)

        plot_frame = QFrame(tab2)
        plot_frame_layout = QVBoxLayout(plot_frame)
        plot_frame.setLayout(plot_frame_layout)
        tab2_layout.addWidget(plot_frame, 0, 0, 3, 3)

        fig2, self.ax2 = plt.subplots()
        style.style_axes(self.ax2, "Wavelength (nm)", "Normalized intensity (%)")
        colors = plt.get_cmap("tab10").colors
        self.plot2_lines = []
        self.plot2_centroid_lines = []
        for channel_index in range(DEVICE_COUNT):
            color = colors[channel_index]
            (line,) = self.ax2.plot(
                [],
                [],
                color=color,
                linestyle="-",
                linewidth=1,
                label=f"Channel {channel_index + 1}",
            )
            centroid_line = self.ax2.axvline(
                x=0,
                color=color,
                linestyle="--",
                linewidth=1,
            )
            self.plot2_lines.append(line)
            self.plot2_centroid_lines.append(centroid_line)
        self._place_normalized_style_legend()

        self.canvas2 = FigureCanvas(fig2)
        plot_frame_layout.addWidget(self.canvas2)
        self.canvas2.mpl_connect("scroll_event", self.on_scroll)

        channel_button_layout = QHBoxLayout()
        channel_button_layout.addStretch()
        self.plot2_channel_buttons = []
        for channel_index in range(DEVICE_COUNT):
            button = _make_channel_toggle_button(
                channel_index,
                colors[channel_index],
            )
            button.toggled.connect(partial(self._set_normalized_channel_visible, channel_index))
            channel_button_layout.addWidget(button)
            self.plot2_channel_buttons.append(button)
        channel_button_layout.addStretch()
        plot_frame_layout.addLayout(channel_button_layout)

        auto_button = QPushButton("自适应")
        auto_button.setFixedWidth(AUTO_BUTTON_WIDTH)
        auto_button.clicked.connect(self.auto_rescale2)
        tab2_layout.addWidget(auto_button, 3, 0)

        toolbar = NavigationToolbar(self.canvas2, plot_frame)
        toolbar.setFixedHeight(TOOLBAR_HEIGHT)
        toolbar.setIconSize(QSize(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE))
        tab2_layout.addWidget(toolbar, 3, 1, 1, 1)

    def auto_rescale2(self):
        try:
            wavelengths = np.concatenate(self.wavelengths)
            spectra = np.concatenate(self.normalized_spectra)
            wavelength_margin = max(float(np.ptp(wavelengths)) * 0.02, 1.0)
            intensity_margin = max(float(np.ptp(spectra)) * 0.1, 1.0)
            self.ax2.set_xlim(
                float(np.min(wavelengths)) - wavelength_margin,
                float(np.max(wavelengths)) + wavelength_margin,
            )
            self.ax2.set_ylim(
                float(np.min(spectra)) - intensity_margin,
                float(np.max(spectra)) + intensity_margin,
            )
            self.canvas2.draw_idle()
        except (AttributeError, ValueError):
            QMessageBox.warning(self, "数据错误：", "请开始测试。")

    def _set_normalized_channel_visible(self, channel_index, visible):
        self.plot2_lines[channel_index].set_visible(visible)
        self.plot2_centroid_lines[channel_index].set_visible(visible)
        self.canvas2.draw_idle()

    def _place_normalized_style_legend(self):
        self.ax2.legend(
            handles=[
                Line2D(
                    [0],
                    [0],
                    color="black",
                    linestyle="--",
                    linewidth=1,
                    label="Centroid",
                )
            ],
            loc="upper left",
            fontsize=8,
            frameon=False,
        )


class SpectrometerTab3:
    def __init__(self):
        super().__init__()

    def build_tab3(self):
        tab3 = QWidget()
        self.notebook.addTab(tab3, "时序")
        tab3_layout = QGridLayout(tab3)

        plot_frame = QFrame(tab3)
        plot_frame_layout = QVBoxLayout(plot_frame)
        plot_frame.setLayout(plot_frame_layout)
        tab3_layout.addWidget(plot_frame, 0, 0, 3, 3)

        fig3, self.ax3 = plt.subplots()
        style.style_axes(self.ax3, "Time (s)", "Dip wavelength (nm)")
        colors = plt.get_cmap("tab10").colors
        self.plot3_centroid_lines = []
        self.plot3_smoothed_lines = []
        self.plot3_minimum_lines = []
        for channel_index in range(DEVICE_COUNT):
            color = colors[channel_index]
            (centroid_line,) = self.ax3.plot(
                [],
                [],
                color=color,
                linestyle="-",
                linewidth=1,
                alpha=0.35,
                label="_nolegend_",
            )
            (smoothed_line,) = self.ax3.plot(
                [],
                [],
                color=color,
                linestyle="-",
                linewidth=2.2,
                label=f"Channel {channel_index + 1}",
            )
            (minimum_line,) = self.ax3.plot(
                [],
                [],
                color=color,
                linestyle=":",
                linewidth=1,
                label="_nolegend_",
            )
            self.plot3_centroid_lines.append(centroid_line)
            self.plot3_smoothed_lines.append(smoothed_line)
            self.plot3_minimum_lines.append(minimum_line)
        self._place_time_style_legend()

        self.canvas3 = FigureCanvas(fig3)
        plot_frame_layout.addWidget(self.canvas3)
        self.canvas3.mpl_connect("scroll_event", self.on_scroll)

        channel_button_layout = QHBoxLayout()
        channel_button_layout.addStretch()
        self.plot3_channel_buttons = []
        for channel_index in range(DEVICE_COUNT):
            button = _make_channel_toggle_button(
                channel_index,
                colors[channel_index],
            )
            button.toggled.connect(partial(self._set_time_channel_visible, channel_index))
            channel_button_layout.addWidget(button)
            self.plot3_channel_buttons.append(button)
        channel_button_layout.addStretch()
        plot_frame_layout.addLayout(channel_button_layout)

        auto_button = QPushButton("自适应")
        auto_button.setFixedWidth(AUTO_BUTTON_WIDTH)
        auto_button.clicked.connect(self.auto_rescale3)
        tab3_layout.addWidget(auto_button, 3, 0)

        toolbar = NavigationToolbar(self.canvas3, plot_frame)
        toolbar.setFixedHeight(TOOLBAR_HEIGHT)
        toolbar.setIconSize(QSize(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE))
        tab3_layout.addWidget(toolbar, 3, 1, 1, 1)

    def auto_rescale3(self):
        try:
            xmax = (int(self.times[-1] / self.scale_factor_x) + 1) * self.scale_factor_x
            self.ax3.set_xlim(0, xmax)
            values = np.concatenate(
                [
                    np.asarray(channel_values)
                    for channel_values in self.centroids + self.raw_minima
                    if channel_values
                ]
            )
            delta = max(float(np.ptp(values)), 1.0)
            self.ax3.set_ylim(
                float(np.min(values)) - 0.1 * delta,
                float(np.max(values)) + 0.1 * delta,
            )
            self.canvas3.draw_idle()
        except (IndexError, ValueError):
            QMessageBox.warning(self, "数据错误：", "请开始测试。")

    def _set_time_channel_visible(self, channel_index, visible):
        self.plot3_centroid_lines[channel_index].set_visible(visible)
        self.plot3_smoothed_lines[channel_index].set_visible(visible)
        self.plot3_minimum_lines[channel_index].set_visible(visible)
        self.canvas3.draw_idle()

    def _place_time_style_legend(self):
        self.ax3.legend(
            handles=[
                Line2D(
                    [0],
                    [0],
                    color="black",
                    linestyle="-",
                    linewidth=1,
                    alpha=0.35,
                    label="Centroid",
                ),
                Line2D(
                    [0],
                    [0],
                    color="black",
                    linestyle="-",
                    linewidth=2.2,
                    label="Smoothed centroid",
                ),
                Line2D(
                    [0],
                    [0],
                    color="black",
                    linestyle=":",
                    linewidth=1,
                    label="Raw minimum",
                ),
            ],
            loc="upper left",
            fontsize=8,
            frameon=False,
        )


class SpectrometerTab4:
    def __init__(self):
        super().__init__()
        self.record_counter = 0
        self.entries = []

    def build_tab4(self):
        tab4 = QWidget()
        self.notebook.addTab(tab4, "结果分析")
        tab4_layout = QGridLayout(tab4)

        ## 选择文件模块
        flow_frame = QGroupBox("文件")
        flow_frame.setFixedHeight(250)
        flow_frame.setFixedWidth(1200)
        flow_layout = QGridLayout(flow_frame)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        self.scrollable_frame = QWidget()
        self.scrollable_layout = QVBoxLayout(self.scrollable_frame)
        self.inner_layout_file = QGridLayout()
        scroll_area.setWidget(self.scrollable_frame)
        flow_layout.addWidget(scroll_area, 0, 0, 1, 2)
        self.scrollable_layout.addLayout(self.inner_layout_file)

        self.select_file_btn = QPushButton("选择文件")
        self.select_file_btn.clicked.connect(self.choose_files)
        flow_layout.addWidget(self.select_file_btn, 1, 0)

        self.clear_file_btn = QPushButton("清除文件")
        self.clear_file_btn.clicked.connect(self.clear_files)
        flow_layout.addWidget(self.clear_file_btn, 1, 1)

        self.analysis_button = QPushButton("分析")
        self.analysis_button.clicked.connect(self.analyze)
        flow_layout.addWidget(self.analysis_button, 2, 0)

        self.export_button = QPushButton("导出数据")
        self.export_button.clicked.connect(self.export_data)
        flow_layout.addWidget(self.export_button, 2, 1)

        tab4_layout.addWidget(flow_frame, 0, 0)

        ## 视图模块
        plot_frame = QGroupBox("视图")
        plot_frame.setFixedHeight(450)
        plot_frame.setFixedWidth(1200)
        plot_layout = QGridLayout(plot_frame)

        fig4, self.ax4 = plt.subplots()
        self._style_analysis_axes()

        self.canvas4 = FigureCanvas(fig4)
        plot_layout.addWidget(self.canvas4)
        self.canvas4.mpl_connect("scroll_event", self.on_scroll)

        tab4_layout.addWidget(plot_frame, 1, 0)

        # 结果表格
        table_frame = QGroupBox("结果")
        table_frame.setFixedHeight(200)
        table_frame.setFixedWidth(1200)
        table_layout = QGridLayout(table_frame)

        self.table = QTableWidget()
        table_layout.addWidget(self.table)

        tab4_layout.addWidget(table_frame, 2, 0)

    def choose_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择文件", "", "所有文件 (*)")
        for file in files:
            entry = FileEntry(file)
            self.entries.append(entry)
            self.inner_layout_file.addWidget(entry)

    def clear_files(self):
        for i in reversed(range(self.inner_layout_file.count())):
            item = self.inner_layout_file.itemAt(i)
            self.inner_layout_file.removeItem(item)
            item.widget().deleteLater()
        self.entries = []

    @staticmethod
    def calculate_kon(k_b, c, m):
        """
        unit of c: ug/ml
        unit of m: kDa
        """
        k_on = k_b / (c / m * 10e-6)
        return k_on

    def _style_analysis_axes(self):
        style.style_axes(self.ax4, "Time (s)", "Shift (nm)")
        self.ax4.figure.subplots_adjust(left=0.08, right=0.98, bottom=0.16, top=0.95)

    def analyze(self):
        # 清空画布和表格
        self.ax4.clear()
        self._style_analysis_axes()
        self.table.clear()
        self.results = []
        for entry in self.entries:
            var = entry.get_vars()
            try:
                (k_b, k_off), data = analysis(
                    file_path=var["filename"],
                    position_on=var["binding_pos"],
                    position_off=var["release_pos"],
                )
                x, y, y_fit = data
                k_on = self.calculate_kon(
                    k_b=float(k_b), c=float(var["concentration"]), m=float(var["mass"])
                )
                k_d = k_off / k_on

                self.ax4.plot(x, y, label=var["concentration"])
                self.ax4.plot(x, y_fit, label="")

                self.results.append(
                    [
                        var["filename"].split("/")[-1],
                        var["binding_pos"],
                        var["release_pos"],
                        var["concentration"],
                        var["mass"],
                        f"{k_on:.2e}",
                        f"{k_off:.2e}",
                        f"{k_d:.2e}",
                    ]
                )
            except Exception:
                QMessageBox.warning(
                    self, "数据读取失败", f"文件 {var['filename']} 读取错误：请检查输入数据！"
                )
                continue
        self.ax4.legend()
        self.canvas4.draw()

        # 显示结果表格
        self.header = [
            "文件",
            "结合位置",
            "解离位置",
            "质量浓度(ug/ml)",
            "分子质量(K*Da)",
            "k_on(1/M)",
            "k_off",
            "k_d(M)",
        ]
        self.table.setRowCount(len(self.results))
        self.table.setColumnCount(len(self.header))
        self.table.setHorizontalHeaderLabels(self.header)
        self.table.horizontalHeader().setStretchLastSection(True)
        for i, row in enumerate(self.results):
            for j, val in enumerate(row):
                data = QTableWidgetItem(str(val))
                data.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, j, data)

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setStyleSheet(
            "QHeaderView::section {"
            "background-color: #d3d3d3;"  # 浅灰色
            "padding: 4px;"
            "border: 1px solid #c8c8c8;"
            "}"
        )

    def export_data(self):
        try:
            df = pd.DataFrame(self.results, columns=self.header)
            report_filename = make_report_file_name()
            report_filepath = f"{self.project_folderpath}/{report_filename}"
            with pd.ExcelWriter(path=report_filepath) as writer:
                df.to_excel(writer, sheet_name="结果", index=False)
            QMessageBox.warning(self, "导出数据", f"已生成分析报告：{report_filepath}")

        except AttributeError:
            QMessageBox.warning(self, "导入错误：", "请导入数据并分析。")


class FileEntry(QWidget):
    """单个文件的输入块"""

    def __init__(self, filename, parent=None):
        super().__init__(parent)
        self.filename = filename
        layout = QHBoxLayout()
        layout.setContentsMargins(2, 2, 2, 2)
        self.setLayout(layout)

        label1 = QLabel("文件：")
        label2 = QLabel("结合位置：")
        label3 = QLabel("解离位置：")
        label4 = QLabel("质量浓度(ug/ml):")
        label5 = QLabel("分子质量(K*Da):")

        self.file_label = QLabel(filename.split("/")[-1])
        self.file_label.setFixedWidth(300)
        self.binding_pos = QLineEdit()
        self.release_pos = QLineEdit()
        self.concentration = QLineEdit()
        self.mass = QLineEdit()

        layout.addWidget(label1)
        layout.addWidget(self.file_label)
        layout.addWidget(label2)
        layout.addWidget(self.binding_pos)
        layout.addWidget(label3)
        layout.addWidget(self.release_pos)
        layout.addWidget(label4)
        layout.addWidget(self.concentration)
        layout.addWidget(label5)
        layout.addWidget(self.mass)

    def get_vars(self):
        return {
            "filename": self.filename,
            "binding_pos": self.binding_pos.text(),
            "release_pos": self.release_pos.text(),
            "concentration": self.concentration.text(),
            "mass": self.mass.text(),
        }


class SpectrometerDisplaceWindows(
    SpectrometerTab1,
    SpectrometerTab2,
    SpectrometerTab3,
    SpectrometerTab4,
):
    def __init__(self):
        super().__init__()
        pass

    def build_plot_block(self):
        self.paned = QSplitter(self)
        self.layout.addWidget(self.paned, 0, 1, 4, 1)

        self.notebook = QTabWidget(self.paned)
        self.paned.addWidget(self.notebook)

        self.build_tab1()
        self.build_tab2()
        self.build_tab3()
        self.build_tab4()


class App(
    QMainWindow,
    ViberatorWindow,
    ControllerWindows,
    SpectrometerControlWindow,
    SpectrometerDisplaceWindows,
):
    def __init__(self):
        super().__init__()
        self.record_counter = 0

        self.init_UI()
        self.build_viberator_block()
        self.build_spec_block()
        self.build_channel_block()
        self.build_flow_block()
        self.build_plot_block()

    def init_UI(self):
        self.setWindowTitle("FiberX")
        self.central_widget = QWidget()
        self.central_widget.setObjectName("central")
        self.setCentralWidget(self.central_widget)
        self.layout = QGridLayout(self.central_widget)
        self.layout.setContentsMargins(16, 16, 16, 16)
        self.layout.setHorizontalSpacing(14)
        self.layout.setVerticalSpacing(12)
        self.layout.setColumnMinimumWidth(0, LEFT_COLUMN_MIN_WIDTH)
        self.layout.setColumnStretch(1, 1)

    def closeEvent(self, event):
        if self.int_timer is not None:
            self.int_timer.stop()
        sample_timer = getattr(self, "sample_timer", None)
        if sample_timer is not None:
            sample_timer.stop()
        if self.signal_generator is not None:
            self.signal_generator.close_spectrometers()
        for canvas_name in ("canvas1", "canvas2", "canvas3", "canvas4"):
            canvas = getattr(self, canvas_name, None)
            if canvas is not None:
                plt.close(canvas.figure)
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyleSheet(style.APP_QSS)
    window = App()
    window.showMaximized()
    window.setFocus()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
