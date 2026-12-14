import os
import time

import pandas as pd


def make_result_file_name():
    timestr = time.strftime("%y%m%d-%H%M%S")
    result_filename = f"results-{timestr}.xlsx"
    return result_filename


def make_report_file_name():
    timestr = time.strftime("%y%m%d-%H%M%S")
    result_filename = f"report-{timestr}.xlsx"
    return result_filename


def save_sheet(x, y, file_path, sheet_name):
    df = pd.DataFrame({"wavelength": x, "intensity": y})
    with pd.ExcelWriter(file_path) as writer:
        df.to_excel(writer, sheet_name=sheet_name, index=False)


def save_file(x, y, file_path):
    df = pd.DataFrame({"wavelength": x, "intensity": y})
    df.to_csv(file_path, lineterminator="\n")


def load_file(file_path):
    df = pd.read_csv(file_path)
    x, y = df["wavelength"].values, df["intensity"].values
    return x, y


def make_dark_file():
    timestr = time.strftime("%y%m%d-%H%M%S")
    filename = "dark-" + timestr + ".csv"
    return filename


def save_dark_file(x, y, folder):
    filename = make_dark_file()
    path = os.path.join(folder, filename)
    save_file(x, y, file_path=path)


def make_ref_file():
    timestr = time.strftime("%y%m%d-%H%M%S")
    filename = "ref-" + timestr + ".csv"
    return filename


def save_bright_file(x, y, folder):
    filename = make_ref_file()
    path = os.path.join(folder, filename)
    save_file(x, y, file_path=path)


def make_results_file():
    timestr = time.strftime("%y%m%d-%H%M%S")
    filename = "result-" + timestr + ".xlsx"
    return filename


def make_results_path(folder):
    filename = make_results_file()
    path = os.path.join(folder, filename)
    return path
