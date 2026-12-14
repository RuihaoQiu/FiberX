from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from matplotlib.colors import to_hex

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from fiberx import app


class FakeSignalGenerator:
    def __init__(
        self,
        *,
        device_count,
        integration_times,
        allow_missing=False,
        connected_channel_indices=None,
    ):
        self.device_count = device_count
        self.integration_times = integration_times
        self.allow_missing = allow_missing
        self.connected_channel_indices = list(
            range(device_count) if connected_channel_indices is None else connected_channel_indices
        )
        self.missing_channel_indices = [
            channel_index
            for channel_index in range(device_count)
            if channel_index not in self.connected_channel_indices
        ]
        self.detected_device_count = len(self.connected_channel_indices)
        self.wavelengths = [np.array([400.0, 500.0, 600.0]) for _ in self.connected_channel_indices]
        self.spectra = [
            np.array([channel, channel + 1, channel + 2], dtype=float)
            for channel in self.connected_channel_indices
        ]
        self.devices = [
            SimpleNamespace(
                channel_number=channel + 1,
                channel_index=channel,
                serial_number=f"serial-{channel + 1}",
            )
            for channel in self.connected_channel_indices
        ]
        self.integration_updates = []
        self.closed = False

    def generate_all_x(self):
        return [values.copy() for values in self.wavelengths]

    def generate_all_y(self):
        return [values.copy() for values in self.spectra]

    def set_integration_time(self, channel_index, integration_time_us):
        self.integration_updates.append((channel_index, integration_time_us))

    def close_spectrometers(self):
        self.closed = True


@pytest.fixture(scope="module")
def qt_app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qt_app):
    with (
        patch("fiberx.app.Controller3d"),
        patch("fiberx.app.Viberator"),
    ):
        app_window = app.App()
    yield app_window
    app_window.pulse_spec()
    app_window.close()


def test_spectrum_tab_builds_eight_curves_and_inputs(window) -> None:
    assert len(window.plot1_lines) == app.DEVICE_COUNT == 8
    assert len(window.plot1_channel_buttons) == 8
    assert len(window.plot2_lines) == 8
    assert len(window.plot2_centroid_lines) == 8
    assert len(window.plot2_channel_buttons) == 8
    assert len(window.plot3_centroid_lines) == 8
    assert len(window.plot3_smoothed_lines) == 8
    assert len(window.plot3_minimum_lines) == 8
    assert len(window.plot3_channel_buttons) == 8
    assert len(window.int_entries) == app.DEVICE_COUNT
    assert window.sample_interval_entry.text() == "200"


def test_fixed_control_sections_do_not_overlap(window, qt_app) -> None:
    window.resize(1_800, 1_000)
    window.show()
    qt_app.processEvents()

    assert not hasattr(window, "control_scroll_area")
    assert window.plate_frame.geometry().bottom() < window.flow_frame.geometry().top()

    last_well = window.well_buttons["H12"]
    well_bottom = last_well.mapTo(
        window.plate_frame,
        last_well.rect().bottomRight(),
    ).y()
    assert well_bottom < window.plate_frame.height()


def test_clicking_a_well_adds_it_to_the_flow(window) -> None:
    window.well_buttons["B7"].click()

    assert window.get_all_inputs()[0] == "B7"


def test_wells_in_the_flow_are_marked_until_cleared(window) -> None:
    window.well_buttons["B7"].click()
    marked = window.well_buttons["B7"].property("selected")
    window.clear_textboxes()

    assert (marked, window.well_buttons["B7"].property("selected")) == (True, False)


def test_start_spectrometer_acquires_and_plots_all_channels(window) -> None:
    created_generators = []

    def create_generator(**kwargs):
        generator = FakeSignalGenerator(**kwargs)
        created_generators.append(generator)
        return generator

    with patch("fiberx.app.SignalGenerator", side_effect=create_generator):
        window.start_spec()

    generator = created_generators[0]
    assert generator.device_count == 8
    assert generator.allow_missing
    assert generator.integration_times == [40_000] * 8
    assert len(window.wavelengths) == 8
    assert len(window.spectra) == 8
    assert window.int_timer.isActive()

    for channel_index, line in enumerate(window.plot1_lines):
        np.testing.assert_array_equal(line.get_xdata(), generator.wavelengths[channel_index])
        np.testing.assert_array_equal(line.get_ydata(), generator.spectra[channel_index])
        assert line.get_label() == f"Channel {channel_index + 1}"
        assert window.plot2_lines[channel_index].get_label() == (f"Channel {channel_index + 1}")
        assert window.plot3_smoothed_lines[channel_index].get_label() == (
            f"Channel {channel_index + 1}"
        )


def test_start_spectrometer_keeps_disconnected_channels_offline(window) -> None:
    connected_channels = [0, 2, 5, 7]

    def create_generator(**kwargs):
        return FakeSignalGenerator(
            **kwargs,
            connected_channel_indices=connected_channels,
        )

    with patch("fiberx.app.SignalGenerator", side_effect=create_generator):
        window.start_spec()

    assert window.active_channel_indices == connected_channels
    assert len(window.spectra) == 4
    for device_index, channel_index in enumerate(connected_channels):
        np.testing.assert_array_equal(
            window.plot1_lines[channel_index].get_ydata(),
            window.signal_generator.spectra[device_index],
        )
        assert window.int_entries[channel_index].isEnabled()
        assert window.plot1_channel_buttons[channel_index].isEnabled()

    for channel_index in {1, 3, 4, 6}:
        assert not window.int_entries[channel_index].isEnabled()
        assert not window.plot1_channel_buttons[channel_index].isEnabled()
        assert not window.plot1_lines[channel_index].get_visible()

    window.reference_spectra = [spectrum.copy() for spectrum in window.spectra]
    window.update_data_plot2()
    window.update_data()
    window.update_plot2()
    window.update_plot3()

    assert window.times == [0.0]
    for channel_index in connected_channels:
        assert len(window.centroids[channel_index]) == 1
        assert len(window.raw_minima[channel_index]) == 1
    for channel_index in {1, 3, 4, 6}:
        assert not window.centroids[channel_index]
        assert not window.raw_minima[channel_index]


def test_normalization_and_tracking_use_channel_collections(window) -> None:
    generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
    )
    window.signal_generator = generator
    window.active_channel_indices = generator.connected_channel_indices
    window.wavelengths = generator.generate_all_x()
    window.spectra = generator.generate_all_y()
    window.reference_spectra = [values.copy() for values in window.spectra]

    window.update_data_plot2()
    window.update_data()

    assert len(window.normalized_spectra) == 8
    assert all(len(values) == 1 for values in window.centroids)
    assert all(len(values) == 1 for values in window.smoothed_centroids)
    assert all(len(values) == 1 for values in window.raw_minima)
    assert len(window.current_centroids) == 8
    assert not hasattr(window, "centroids1")
    assert not hasattr(window, "y1_ab")


def test_normalized_and_time_tabs_update_all_channel_curves(window) -> None:
    generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
    )
    window.signal_generator = generator
    window.active_channel_indices = generator.connected_channel_indices
    window.wavelengths = generator.generate_all_x()
    window.spectra = generator.generate_all_y()
    window.reference_spectra = [values.copy() for values in window.spectra]

    window.update_data_plot2()
    window.update_data()
    window.update_plot2()
    window.update_plot3()

    for channel_index in range(8):
        np.testing.assert_array_equal(
            window.plot2_lines[channel_index].get_xdata(),
            window.wavelengths[channel_index],
        )
        np.testing.assert_array_equal(
            window.plot2_lines[channel_index].get_ydata(),
            window.normalized_spectra[channel_index],
        )
        np.testing.assert_array_equal(
            window.plot2_centroid_lines[channel_index].get_xdata(),
            [window.current_centroids[channel_index]] * 2,
        )
        np.testing.assert_array_equal(
            window.plot3_centroid_lines[channel_index].get_ydata(),
            window.centroids[channel_index],
        )
        np.testing.assert_array_equal(
            window.plot3_smoothed_lines[channel_index].get_ydata(),
            window.smoothed_centroids[channel_index],
        )
        np.testing.assert_array_equal(
            window.plot3_minimum_lines[channel_index].get_ydata(),
            window.raw_minima[channel_index],
        )


def test_channel_buttons_toggle_matching_curves(window) -> None:
    for channel_index in range(8):
        spectrum_button = window.plot1_channel_buttons[channel_index]
        normalized_button = window.plot2_channel_buttons[channel_index]
        time_button = window.plot3_channel_buttons[channel_index]
        spectrum_color = to_hex(window.plot1_lines[channel_index].get_color())
        normalized_color = to_hex(window.plot2_lines[channel_index].get_color())
        time_color = to_hex(window.plot3_smoothed_lines[channel_index].get_color())

        assert spectrum_button.text() == f"●  CH{channel_index + 1}"
        assert normalized_button.text() == f"●  CH{channel_index + 1}"
        assert time_button.text() == f"●  CH{channel_index + 1}"
        assert spectrum_color in spectrum_button.styleSheet()
        assert normalized_color in normalized_button.styleSheet()
        assert time_color in time_button.styleSheet()

        spectrum_button.setChecked(False)
        assert not window.plot1_lines[channel_index].get_visible()
        spectrum_button.setChecked(True)
        assert window.plot1_lines[channel_index].get_visible()

        normalized_button.setChecked(False)
        assert not window.plot2_lines[channel_index].get_visible()
        assert not window.plot2_centroid_lines[channel_index].get_visible()
        normalized_button.setChecked(True)
        assert window.plot2_lines[channel_index].get_visible()
        assert window.plot2_centroid_lines[channel_index].get_visible()

        time_button.setChecked(False)
        assert not window.plot3_centroid_lines[channel_index].get_visible()
        assert not window.plot3_smoothed_lines[channel_index].get_visible()
        assert not window.plot3_minimum_lines[channel_index].get_visible()
        time_button.setChecked(True)
        assert window.plot3_centroid_lines[channel_index].get_visible()
        assert window.plot3_smoothed_lines[channel_index].get_visible()
        assert window.plot3_minimum_lines[channel_index].get_visible()


def test_flow_sampling_and_preview_timers_are_mutually_exclusive(window) -> None:
    window.signal_generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
    )
    window.int_timer = QTimer(window)
    window.int_timer.start(200)
    window.fft_reference_ready = True

    window.start_absorb(2)

    sample_timer = window.sample_timer
    assert not window.fft_reference_ready
    assert not window.int_timer.isActive()
    assert sample_timer.isActive()
    assert window.active_flow_duration == 2

    window.start_absorb(0)

    assert not sample_timer.isActive()
    assert window.int_timer.isActive()
    assert window.active_flow_duration == 0

    window.fft_reference_ready = True
    window.start_absorb(3)
    assert not window.fft_reference_ready
    assert window.sample_timer is sample_timer
    assert not window.int_timer.isActive()
    assert sample_timer.isActive()

    window.pulse_spec()
    assert not window.int_timer.isActive()
    assert not sample_timer.isActive()


def test_flow_updates_raw_plot_when_first_tab_is_visible(window) -> None:
    window.notebook.setCurrentIndex(0)
    window.break_idx_list = [0]
    window.n_sample = 0
    window.inited_plots = True

    with (
        patch.object(window, "update_data_plot1"),
        patch.object(window, "update_data_plot2"),
        patch.object(window, "update_data"),
        patch.object(window, "update_plot1") as update_raw_plot,
    ):
        window.update_plots(signal=1)

    update_raw_plot.assert_called_once_with()


def test_existing_generator_receives_all_integration_time_updates(window) -> None:
    generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
    )
    window.signal_generator = generator
    window.active_channel_indices = generator.connected_channel_indices
    window.wavelengths = generator.generate_all_x()
    for channel_index, entry in enumerate(window.int_entries):
        entry.setText(str(20 + channel_index))

    window.start_spec()

    assert generator.integration_updates == [
        (channel_index, (20 + channel_index) * 1000) for channel_index in range(8)
    ]


def test_existing_generator_updates_only_connected_channels(window) -> None:
    connected_channels = [0, 2, 5, 7]
    generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
        connected_channel_indices=connected_channels,
    )
    window.signal_generator = generator
    window.active_channel_indices = generator.connected_channel_indices
    window.wavelengths = generator.generate_all_x()
    for channel_index, entry in enumerate(window.int_entries):
        entry.setText(str(20 + channel_index))

    window.start_spec()

    assert generator.integration_updates == [
        (channel_index, (20 + channel_index) * 1000) for channel_index in connected_channels
    ]


def test_export_sheets_contain_all_eight_channels(window, tmp_path) -> None:
    generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
    )
    window.signal_generator = generator
    window.active_channel_indices = generator.connected_channel_indices
    window.wavelengths = generator.generate_all_x()
    window.reference_spectra = generator.generate_all_y()
    window.normalized_spectra = generator.generate_all_y()
    window.times = [0.0]
    window.centroids = [[500.0 + channel] for channel in range(8)]
    window.smoothed_centroids = [[500.0 + channel] for channel in range(8)]
    window.raw_minima = [[499.0 + channel] for channel in range(8)]
    window.all_paths = [("A1", 1)]
    window.break_idx_list = [0]
    output_path = tmp_path / "eight-channel-results.xlsx"

    with pd.ExcelWriter(output_path) as writer:
        window.save_ref_sheet(writer)
        window.save_normalized_sheet(writer)
        window.save_time_sheet(writer)

    reference = pd.read_excel(output_path, sheet_name="参考光谱")
    normalized = pd.read_excel(output_path, sheet_name="归一化")
    timing = pd.read_excel(output_path, sheet_name="时序")

    assert len(reference.columns) == 16
    assert len(normalized.columns) == 16
    assert timing["通道"].tolist() == list(range(1, 9))
    assert timing["设备序列号"].tolist() == [f"serial-{channel}" for channel in range(1, 9)]


def test_export_sheets_contain_only_connected_channels(window, tmp_path) -> None:
    connected_channels = [0, 2, 5, 7]
    generator = FakeSignalGenerator(
        device_count=8,
        integration_times=[40_000] * 8,
        connected_channel_indices=connected_channels,
    )
    window.signal_generator = generator
    window.active_channel_indices = generator.connected_channel_indices
    window.wavelengths = generator.generate_all_x()
    window.reference_spectra = generator.generate_all_y()
    window.normalized_spectra = generator.generate_all_y()
    window.times = [0.0]
    window.centroids = [[] for _ in range(8)]
    window.smoothed_centroids = [[] for _ in range(8)]
    window.raw_minima = [[] for _ in range(8)]
    for channel_index in connected_channels:
        window.centroids[channel_index] = [500.0 + channel_index]
        window.smoothed_centroids[channel_index] = [500.0 + channel_index]
        window.raw_minima[channel_index] = [499.0 + channel_index]
    window.all_paths = [("A1", 1)]
    window.break_idx_list = [0]
    output_path = tmp_path / "partial-channel-results.xlsx"

    with pd.ExcelWriter(output_path) as writer:
        window.save_ref_sheet(writer)
        window.save_normalized_sheet(writer)
        window.save_time_sheet(writer)

    reference = pd.read_excel(output_path, sheet_name=0)
    normalized = pd.read_excel(output_path, sheet_name=1)
    timing = pd.read_excel(output_path, sheet_name=2)

    assert len(reference.columns) == 8
    assert len(normalized.columns) == 8
    assert timing.iloc[:, 5].tolist() == [1, 3, 6, 8]
    assert timing.iloc[:, 6].tolist() == [
        "serial-1",
        "serial-3",
        "serial-6",
        "serial-8",
    ]


def test_invalid_integration_time_is_reported_without_opening_hardware(window) -> None:
    window.int_entries[3].setText("0")
    window.signal_generator = None

    with (
        patch("fiberx.app.SignalGenerator") as generator_class,
        patch.object(app.QMessageBox, "warning") as warning,
    ):
        window.start_spec()

    generator_class.assert_not_called()
    warning.assert_called_once()


def test_flow_cannot_start_before_all_spectrometers_are_ready(window) -> None:
    window.signal_generator = None
    window.spectra = []

    with (
        patch.object(app.QMessageBox, "warning") as warning,
        patch("fiberx.app.FlowThread") as flow_thread,
    ):
        window.start_flow()

    warning.assert_called_once()
    flow_thread.assert_not_called()


def test_closing_window_releases_spectrometer_workers(window) -> None:
    generator = MagicMock()
    window.signal_generator = generator

    window.close()

    generator.close_spectrometers.assert_called_once_with()
