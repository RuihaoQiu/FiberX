# Hardware

FiberX drives three kinds of device. All of them are optional at start-up: a channel or
device that is missing is shown as offline, and the rest keep working.

## Spectrometers

- Up to eight Ocean Optics spectrometers, read through the SeaBreeze SDK (`SeaSDKx64.dll`).
- The DLL is vendor software and is not in this repository. Put it in the folder you start
  FiberX from (the repository root when you use `uv run fiberx`).
- Channels are matched to devices by serial number: `CHANNEL_SERIAL_NUMBERS` in
  [`src/fiberx/spectrometer.py`](../src/fiberx/spectrometer.py). Change it for your devices.
- Each spectrometer runs in its own worker process pinned to one physical core, because the
  SDK keeps process-global state and is not thread-safe.

To check a new setup:

```sh
uv run python scripts/probe_parallel_spectrometers.py      # find devices and their serials
uv run python scripts/benchmark_spectrometers.py           # time parallel reads
```

## 3-axis stage

Moves the fiber probe between wells of the plate (`A1` to `H12`). Serial, 9600 baud,
default port `COM8` ([`controller3d.py`](../src/fiberx/controller3d.py)).

## Vibrator

Temperature, shaking speed and the sample clip. Serial, 9600 baud, default port `COM15`
([`viberator.py`](../src/fiberx/viberator.py)).

## Hardware tests

Tests marked `hardware` talk to real devices and are skipped in CI:

```sh
uv run pytest -m hardware
```
