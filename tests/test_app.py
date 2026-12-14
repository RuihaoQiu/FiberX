from unittest.mock import patch

import numpy as np
import pytest

# Patch serial to prevent hardware connection when fiberx.app is imported
# (fiberx.app runs `controller = Controller3d()` at module level)
with patch("fiberx.controller3d.serial.Serial"):
    from fiberx.app import ControllerWindows


# --- find_minimum ---


def test_find_minimum_basic():
    y = np.array([3.0, 1.0, 2.0])
    assert ControllerWindows.find_minimum(y) == 1


def test_find_minimum_first_element():
    y = np.array([0.0, 1.0, 2.0])
    assert ControllerWindows.find_minimum(y) == 0


def test_find_minimum_last_element():
    y = np.array([3.0, 2.0, 1.0])
    assert ControllerWindows.find_minimum(y) == 2


# --- make_next_labels ---


def test_make_next_labels_single():
    assert ControllerWindows.make_next_labels(["A1"]) == ["B1"]


def test_make_next_labels_multiple():
    result = ControllerWindows.make_next_labels(["A1", "A3", "C12"])
    assert result == ["B1", "B3", "D12"]


def test_make_next_labels_preserves_number():
    assert ControllerWindows.make_next_labels(["G12"]) == ["H12"]


# --- find_centroid ---


@pytest.fixture
def cw():
    return ControllerWindows.__new__(ControllerWindows)


def test_find_centroid_returns_float(cw):
    x = np.linspace(600, 1002, 500)
    y = 1.0 - 0.5 * np.exp(-((x - 850) ** 2) / (2 * 30**2))
    cx = cw.find_centroid(x, y)
    assert isinstance(cx, float)


def test_find_centroid_near_minimum(cw):
    x = np.linspace(600, 1002, 500)
    y = 1.0 - 0.5 * np.exp(-((x - 850) ** 2) / (2 * 30**2))
    x_min = x[np.argmin(y)]
    cx = cw.find_centroid(x, y)
    assert abs(cx - x_min) < 10


# --- FFT tracking ---


@pytest.mark.parametrize("shifted_center", [350, 1_200])
def test_fft_centroid_tracks_raw_minimum_across_large_shift(cw, shifted_center):
    pixel_indices = np.arange(2_048)
    wavelengths = 450 + 400 * (pixel_indices / pixel_indices[-1]) ** 1.05
    reference_center = 700

    def spectrum(center):
        return 100 - 30 * np.exp(-0.5 * ((pixel_indices - center) / 45) ** 2)

    reference_spectrum = spectrum(reference_center)
    shifted_spectrum = spectrum(shifted_center)
    cw.wavelengths = [wavelengths]
    cw.normalized_spectra = [reference_spectrum]

    cw.prepare_fft_reference()

    fft_centroid = cw.fft_references[0]["anchor"] + cw.fft_shift(
        0,
        shifted_spectrum,
    )
    raw_minimum = cw.raw_minimum(0, shifted_spectrum)
    wavelength_step = wavelengths[shifted_center + 1] - wavelengths[shifted_center]

    assert fft_centroid == pytest.approx(raw_minimum, abs=wavelength_step)


# --- build_path ---
# build_path doesn't use self


def test_build_path_single():
    inputs = ["A1", "50", "sample1"]
    result = ControllerWindows.build_path(None, inputs)
    assert result == [("A1", 50)]


def test_build_path_multiple():
    inputs = ["A1", "30", "s1", "B2", "60", "s2"]
    result = ControllerWindows.build_path(None, inputs)
    assert result == [("A1", 30), ("B2", 60)]


# --- make_label_column ---


def test_make_label_column():
    obj = ControllerWindows.__new__(ControllerWindows)
    obj.all_paths = [("A1", 50), ("B2", 50)]
    obj.break_idx_list = [0, 3]
    obj.active_channel_indices = [0]
    obj.centroids = [[0.1] * 5] + [[] for _ in range(7)]

    labels = obj.make_label_column()
    assert labels == ["A1", "A1", "A1", "B2", "B2"]


def test_make_label_column_single_position():
    obj = ControllerWindows.__new__(ControllerWindows)
    obj.all_paths = [("C3", 50)]
    obj.break_idx_list = [0]
    obj.active_channel_indices = [0]
    obj.centroids = [[0.1] * 4] + [[] for _ in range(7)]

    labels = obj.make_label_column()
    assert labels == ["C3", "C3", "C3", "C3"]
