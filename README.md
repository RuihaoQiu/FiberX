## FiberX — 8-Channel Edition

FiberX is a desktop application for researchers analyzing spectra from optical fiber sensors.
This edition drives up to **eight Ocean Optics spectrometers in parallel**, tracks the absorption
dip of every channel in real time, and runs automated sample flows on a 3-axis stage.

### Features
- **8 parallel channels**: each spectrometer runs in its own worker process; partial setups
  (fewer than eight devices) are supported.
- **Real-time spectra and time series**: raw, reference-corrected and normalized spectra per
  channel, plus centroid-vs-time plots.
- **Sub-pixel dip tracking**: FFT cross-correlation against a reference frame (450–850 nm),
  with upsampling and parabolic peak fitting; the raw minimum is overlaid for comparison.
- **Denoising**: Gaussian smoothing with noise compression.
- **Automated flows**: import a path from Excel (columns `位置`, `时间`, `样品名称`; template in
  `path_template.xlsx`), edit it in the UI, and run it on the 3-axis controller and vibrator.
- **Data export**: save spectra and centroid series for further analysis.

### Requirements
- Windows (the spectrometer SDK is a Windows DLL)
- Python 3.10+
- Ocean Optics SeaBreeze SDK: copy `SeaSDKx64.dll` into the project root. The DLL is
  vendor software and is not included in this repository.

### Installation
```bash
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```
Or with [uv](https://docs.astral.sh/uv/): `uv sync`.

### Run
```bash
python autoflow.py
```

### Tests
```bash
pytest -m "not hardware"
```
Tests marked `hardware` need spectrometers and the stage connected.

### Notes
- The UI is in Chinese.
- Default serial ports: stage `COM8`, vibrator `COM15` (see `controller3d.py`, `viberator.py`).
- The original single-channel FiberX is on the `legacy` branch.
