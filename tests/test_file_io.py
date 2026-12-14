import os
import re
import tempfile

import numpy as np
import pandas as pd

from fiberx.file_io import (
    load_file,
    make_dark_file,
    make_ref_file,
    make_report_file_name,
    make_result_file_name,
    make_results_file,
    make_results_path,
    save_file,
    save_sheet,
)

# --- file naming ---


def test_make_result_file_name_format():
    name = make_result_file_name()
    assert re.match(r"results-\d{6}-\d{6}\.xlsx", name)


def test_make_report_file_name_format():
    name = make_report_file_name()
    assert re.match(r"report-\d{6}-\d{6}\.xlsx", name)


def test_make_dark_file_format():
    name = make_dark_file()
    assert re.match(r"dark-\d{6}-\d{6}\.csv", name)


def test_make_ref_file_format():
    name = make_ref_file()
    assert re.match(r"ref-\d{6}-\d{6}\.csv", name)


def test_make_results_file_format():
    name = make_results_file()
    assert re.match(r"result-\d{6}-\d{6}\.xlsx", name)


def test_make_results_path_contains_folder():
    path = make_results_path("data/project")
    assert path.startswith("data/project")
    assert path.endswith(".xlsx")


# --- save_file / load_file round-trip ---


def test_save_and_load_file():
    x = np.array([400.0, 500.0, 600.0])
    y = np.array([0.1, 0.5, 0.9])
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
        path = f.name
    try:
        save_file(x, y, path)
        x_loaded, y_loaded = load_file(path)
        np.testing.assert_array_almost_equal(x_loaded, x)
        np.testing.assert_array_almost_equal(y_loaded, y)
    finally:
        os.remove(path)


def test_save_file_csv_has_correct_columns():
    x = np.array([1.0, 2.0])
    y = np.array([3.0, 4.0])
    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
        path = f.name
    try:
        save_file(x, y, path)
        df = pd.read_csv(path)
        assert "wavelength" in df.columns
        assert "intensity" in df.columns
    finally:
        os.remove(path)


# --- save_sheet ---


def test_save_sheet_creates_excel_with_correct_data():
    x = np.array([700.0, 800.0, 900.0])
    y = np.array([0.2, 0.4, 0.6])
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        save_sheet(x, y, path, sheet_name="Device 1")
        df = pd.read_excel(path, sheet_name="Device 1")
        assert list(df.columns) == ["wavelength", "intensity"]
        np.testing.assert_array_almost_equal(df["wavelength"].values, x)
        np.testing.assert_array_almost_equal(df["intensity"].values, y)
    finally:
        os.remove(path)
