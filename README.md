# FiberX

[![CI](https://github.com/RuihaoQiu/FiberX/actions/workflows/ci.yml/badge.svg)](https://github.com/RuihaoQiu/FiberX/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey)

**Eight fiber-optic sensors read in parallel, with every absorption dip tracked in real time.**

**[Website](https://ruihaoqiu.github.io/FiberX/)** · [One assay, step by step](#one-assay-step-by-step) · [Hardware](docs/HARDWARE.md) · [Project layout](#project-layout) · [Single-channel version](https://github.com/RuihaoQiu/FiberX/tree/legacy)

FiberX is a desktop app for label-free binding experiments with optical fiber sensors. It reads up
to eight Ocean Optics spectrometers at once, follows how the absorption dip of each fiber moves as
molecules bind, and moves the probes across a 96-well plate on a 3-axis stage, so a whole assay
runs from one recipe.

## One assay, step by step

![How an assay runs in FiberX: plan, connect, reference, normalize, track, time series and fit](docs/images/assay-steps.svg)

A five-minute assay on eight fibers: a PBS baseline, an antigen, then a wash. The animation is
drawn by FiberX's own normalization, dip tracking and curve fitting, run on simulated spectra
([`scripts/make_animation.py`](scripts/make_animation.py)). The simulation's true rates are
0.020 and 0.040 s⁻¹; FiberX recovers 0.020 and 0.041 s⁻¹.

## The app

![FiberX normalized spectra: eight absorption dips with their tracked centroids](docs/images/normalized.png)

<sub>Screenshot with simulated spectra, drawn with
[`scripts/make_screenshots.py`](scripts/make_screenshots.py).</sub>

| View | What you see |
| --- | --- |
| **光谱 (Spectra)** | Raw intensity from each spectrometer, live |
| **归一化 (Normalized)** | Each spectrum divided by its reference, with the tracked dip marked |
| **时序 (Time series)** | Dip position over time: tracked, smoothed, and the raw minimum for comparison |
| **结果分析 (Analysis)** | Association and dissociation fits for a chosen pair of wells |

## How a dip is tracked

1. **Normalize.** Divide each spectrum by its reference and smooth it with a Gaussian filter.
2. **Cross-correlate.** Within 450–850 nm, cross-correlate the curve with the channel's first
   frame using FFTs, upsampled 16×.
3. **Refine.** Fit a parabola to the correlation peak, which gives the shift to a fraction of a
   pixel.
4. **Smooth.** Keep the trend and damp the noise around it.

The raw minimum is drawn alongside, so you can see what the tracking adds.

## Run an assay

- **Plan:** list the wells, times and sample names in Excel (template:
  [`examples/path_template.xlsx`](examples/path_template.xlsx)), import them, and check or
  edit each step in the app.
- **Run:** FiberX moves the probes from well to well on schedule and records the dip position
  of every channel. Temperature, shaking and the sample clip are set from the vibrator panel.
- **Export:** save the reference spectra, normalized spectra and time series to Excel. Fit the
  association and dissociation rate constants for a well pair in the Analysis tab.

## Get started

You need Windows, [uv](https://docs.astral.sh/uv/), and the Ocean Optics SeaBreeze SDK
(`SeaSDKx64.dll`, not included; see [Hardware](docs/HARDWARE.md)).

```powershell
git clone https://github.com/RuihaoQiu/FiberX.git
cd FiberX
uv sync --locked
copy C:\path\to\SeaSDKx64.dll .
uv run fiberx
```

Without uv: `pip install .` and then `fiberx`.

## Project layout

```
src/fiberx/
  app.py              the window: controls, plots and the assay runner
  spectrometer.py     parallel acquisition, one worker process per spectrometer
  controller3d.py     3-axis stage
  viberator.py        temperature, shaking and sample clip
  result_analysis.py  association and dissociation fits
  file_io.py          result and report file names
scripts/              device probe, read benchmark, screenshot and animation generators
tests/                pytest suite; hardware tests are marked
docs/                 hardware notes and images
```

## Development

```sh
uv run pytest -m "not hardware"
uv run ruff check .
uv run ruff format --check .
```

CI runs all three on Windows for every push and pull request.

## Status

- The interface is in Chinese.
- Windows only: the spectrometer SDK is a Windows DLL. The test suite also runs on macOS.
- Stage positions and channel serial numbers are set for one lab's setup; change them in
  `controller3d.py` and `spectrometer.py`.
- The original single-channel FiberX is on the
  [`legacy`](https://github.com/RuihaoQiu/FiberX/tree/legacy) branch.
