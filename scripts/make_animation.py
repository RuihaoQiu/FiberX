"""Draw the README animation: one assay in seven steps, as a self-contained animated SVG.

The numbers come from FiberX's own normalization, dip tracking and curve fitting, run on
simulated spectra. Usage: python scripts/make_animation.py docs/images/assay-steps.svg
"""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_hex
from PyQt6.QtWidgets import QApplication

from fiberx import app
from fiberx.result_analysis import CurveFitter

# Simulated assay: baseline, association, wash; one sample every 200 ms.
SAMPLE_SECONDS = 0.2
PHASES = [("A1", "PBS baseline", 60), ("A2", "Antigen 50 µg/mL", 180), ("A3", "PBS wash", 60)]
ASSOCIATION_START = PHASES[0][2]
WASH_START = ASSOCIATION_START + PHASES[1][2]
END = WASH_START + PHASES[2][2]
TAU_ON, TAU_OFF, WASH_FRACTION = 50.0, 25.0, 0.45
PIXELS = 2048
WAVELENGTHS = np.linspace(340.0, 1020.0, PIXELS)
DIP_CENTERS = [560, 585, 610, 635, 660, 685, 710, 735]
DIP_WIDTH = 70.0
COLORS = [to_hex(c) for c in plt.get_cmap("tab10").colors[:8]]
RNG = np.random.default_rng(7)

# Drawing.
WIDTH, HEIGHT = 800, 412
STEPS = ["Plan", "Connect", "Reference", "Normalize", "Track", "Time series", "Fit"]
SCENE_SECONDS = 4.0
TOTAL = SCENE_SECONDS * len(STEPS)
FADE = 0.3
TRACKED_CHANNEL = 3
FIT_CHANNEL = 7
PLOT_BOX = (60, 140, 680, 190)
SPECTRUM_STEP = 12
TIME_STEP = 10


def source(channel: int) -> np.ndarray:
    amplitude = 26_000 + 2_500 * channel
    return amplitude * np.exp(-(((WAVELENGTHS - 650) / 190) ** 2)) + 900


def shift_at(seconds: float, channel: int) -> float:
    gain = 5.0 + 1.4 * channel
    rise = gain * (1 - np.exp(-max(seconds - ASSOCIATION_START, 0) / TAU_ON))
    if seconds > WASH_START:
        rise -= WASH_FRACTION * gain * (1 - np.exp(-(seconds - WASH_START) / TAU_OFF))
    return rise


def sample(seconds: float, channel: int) -> np.ndarray:
    center = DIP_CENTERS[channel] + shift_at(seconds, channel)
    dip = 1 - 0.38 / (1 + ((WAVELENGTHS - center) / (DIP_WIDTH / 2)) ** 2)
    return source(channel) * dip + RNG.normal(0, 60, PIXELS)


class SimulatedSpectrometers:
    def __init__(self, **kwargs):
        self.connected_channel_indices = list(range(8))
        self.missing_channel_indices = []
        self.detected_device_count = 8
        self.devices = [SimpleNamespace(channel_number=c + 1, channel_index=c) for c in range(8)]
        self.seconds = 0.0

    def generate_all_x(self):
        return [WAVELENGTHS.copy() for _ in range(8)]

    def generate_all_y(self):
        return [sample(self.seconds, c) for c in range(8)]

    def set_integration_time(self, channel_index, integration_time_us):
        pass

    def close_spectrometers(self):
        pass


def run_assay() -> SimpleNamespace:
    """Feed the simulated assay through FiberX's own window logic and keep what we draw."""
    qt = QApplication.instance() or QApplication(sys.argv)
    with patch("fiberx.app.Controller3d"), patch("fiberx.app.Viberator"):
        window = app.App()
    with patch("fiberx.app.SignalGenerator", SimulatedSpectrometers):
        window.start_spec()
    window.pulse_spec()
    window.reference_spectra = [source(c) for c in range(8)]
    generator = window.signal_generator
    first_spectrum, first_normalized, bound_normalized = None, None, None
    bound_step = round(WASH_START / SAMPLE_SECONDS)
    for step in range(round(END / SAMPLE_SECONDS)):
        generator.seconds = step * SAMPLE_SECONDS
        window.update_data_plot1()
        window.update_data_plot2()
        window.update_data()
        if step == 0:
            first_spectrum = window.spectra[TRACKED_CHANNEL]
            first_normalized = [s.copy() for s in window.normalized_spectra]
        if step == bound_step:
            bound_normalized = window.normalized_spectra[TRACKED_CHANNEL].copy()
    result = SimpleNamespace(
        times=np.array(window.times),
        centroids=[np.array(c) for c in window.centroids],
        smoothed=[np.array(c) for c in window.smoothed_centroids],
        first_spectrum=first_spectrum,
        first_normalized=first_normalized,
        bound_normalized=bound_normalized,
    )
    window.close()
    qt.processEvents()
    return result


class Animation:
    """Collects SVG elements and the CSS keyframes that time them."""

    def __init__(self):
        self.css: list[str] = []
        self.count = 0

    def pct(self, seconds: float) -> str:
        return f"{100 * min(max(seconds, 0), TOTAL) / TOTAL:.3f}%"

    def keyframes(self, frames: str, prop: str = "") -> str:
        self.count += 1
        name = f"k{self.count}"
        self.css.append(f"@keyframes {name}{{{frames}}}")
        self.css.append(f".{name}{{animation:{name} {TOTAL}s linear infinite{prop}}}")
        return name

    def scene(self, start: float, end: float) -> str:
        return self.keyframes(
            f"0%,{self.pct(start)}{{opacity:0}}{self.pct(start + FADE)},"
            f"{self.pct(end - FADE)}{{opacity:1}}{self.pct(end)},100%{{opacity:0}}"
        )

    def appear(self, at: float) -> str:
        return self.keyframes(
            f"0%,{self.pct(at)}{{opacity:0}}{self.pct(at + 0.35)},100%{{opacity:1}}"
        )

    def disappear(self, at: float) -> str:
        return self.keyframes(
            f"0%,{self.pct(at)}{{opacity:1}}{self.pct(at + 0.2)},100%{{opacity:0}}"
        )

    def draw(self, start: float, end: float) -> str:
        return self.keyframes(
            f"0%,{self.pct(start)}{{stroke-dashoffset:1}}{self.pct(end)},100%{{stroke-dashoffset:0}}"
        )

    def slide(self, start: float, end: float, dx: float) -> str:
        return self.keyframes(
            f"0%,{self.pct(start)}{{transform:translateX({dx:.1f}px)}}"
            f"{self.pct(end)},100%{{transform:translateX(0)}}",
            prop=";animation-timing-function:ease-in-out",
        )

    def between(self, start: float, end: float) -> str:
        return self.keyframes(
            f"0%,{self.pct(start)}{{opacity:0}}{self.pct(start + 0.05)},{self.pct(end)}{{opacity:1}}"
            f"{self.pct(end + 0.05)},100%{{opacity:0}}"
        )


def to_x(value, box, xlim):
    x0, _, w, _ = box
    return x0 + (np.asarray(value) - xlim[0]) / (xlim[1] - xlim[0]) * w


def to_y(value, box, ylim):
    _, y0, _, h = box
    return y0 + h - (np.asarray(value) - ylim[0]) / (ylim[1] - ylim[0]) * h


def path(xs, ys, box, xlim, ylim) -> str:
    px, py = to_x(xs, box, xlim), to_y(ys, box, ylim)
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in zip(px, py, strict=True))


def curve(anim, xs, ys, box, xlim, ylim, color, start, end, width=2.2) -> str:
    name = anim.draw(start, end)
    style = f"stroke:{color};stroke-width:{width}"
    return (
        f'<path class="curve {name}" pathLength="1" d="{path(xs, ys, box, xlim, ylim)}" '
        f'style="{style}"/>'
    )


def x_axis(box, xlim, ticks, unit) -> str:
    x0, y0, w, h = box
    parts = [f'<line class="axis" x1="{x0}" y1="{y0 + h}" x2="{x0 + w}" y2="{y0 + h}"/>']
    for tick in ticks:
        x = x0 + (tick - xlim[0]) / (xlim[1] - xlim[0]) * w
        parts.append(
            f'<text class="label" x="{x:.1f}" y="{y0 + h + 18}" text-anchor="middle">{tick}</text>'
        )
    parts.append(
        f'<text class="label" x="{x0 + w}" y="{y0 + h + 36}" text-anchor="end">{unit}</text>'
    )
    return "".join(parts)


def y_axis(box, ylim, ticks, unit) -> str:
    x0, y0, w, h = box
    parts = []
    for tick in ticks:
        y = y0 + h - (tick - ylim[0]) / (ylim[1] - ylim[0]) * h
        parts.append(f'<line class="grid" x1="{x0}" y1="{y:.1f}" x2="{x0 + w}" y2="{y:.1f}"/>')
        parts.append(
            f'<text class="label" x="{x0 - 8}" y="{y + 4:.1f}" text-anchor="end">{tick}</text>'
        )
    parts.append(f'<text class="label" x="{x0 - 8}" y="{y0 - 10}" text-anchor="end">{unit}</text>')
    return "".join(parts)


def scene_plan(anim, start) -> str:
    parts = []
    for row, letter in enumerate("ABCDEFGH"):
        parts.append(
            f'<text class="label" x="52" y="{162 + row * 22}" text-anchor="middle">{letter}</text>'
        )
        for column in range(12):
            parts.append(
                f'<circle class="well" cx="{72 + column * 20}" cy="{158 + row * 22}" r="7"/>'
            )
    parts.append(
        '<text class="muted" x="360" y="160">Well</text><text class="muted" x="420" y="160">Time</text>'
    )
    parts.append('<text class="muted" x="490" y="160">Sample</text>')
    for index, (well, name, seconds) in enumerate(PHASES):
        at = start + 0.6 + index * 0.7
        shown = anim.appear(at)
        parts.append(f'<circle class="wellon {shown}" cx="{72 + index * 20}" cy="158" r="7"/>')
        y = 196 + index * 36
        parts.append(
            f'<g class="{shown}"><rect class="row" x="350" y="{y - 22}" width="400" height="32" rx="7"/>'
            f'<text class="strong" x="360" y="{y}">{well}</text><text x="420" y="{y}">{seconds} s</text>'
            f'<text x="490" y="{y}">{name}</text></g>'
        )
    note = anim.appear(start + 2.6)
    parts.append(
        f'<text class="muted {note}" x="360" y="320">Click wells, or import the same table from Excel</text>'
    )
    return "".join(parts)


def scene_connect(anim, start) -> str:
    parts = []
    for channel in range(8):
        x, y = 40 + (channel % 4) * 182, 150 + (channel // 4) * 76
        at = start + 0.5 + channel * 0.22
        on, waiting = anim.appear(at), anim.disappear(at)
        color = COLORS[channel]
        parts.append(
            f'<rect class="chip" x="{x}" y="{y}" width="166" height="60" rx="10"/>'
            f'<circle class="spent" cx="{x + 24}" cy="{y + 30}" r="7"/>'
            f'<text class="strong" x="{x + 42}" y="{y + 27}">CH{channel + 1}</text>'
            f'<text class="muted {waiting}" x="{x + 42}" y="{y + 45}">waiting</text>'
            f'<g class="{on}"><rect x="{x}" y="{y}" width="166" height="60" rx="10" '
            f'style="fill:{color};fill-opacity:.1;stroke:{color};stroke-opacity:.5"/>'
            f'<circle cx="{x + 24}" cy="{y + 30}" r="7" style="fill:{color}"/>'
            f'<text x="{x + 42}" y="{y + 45}" style="fill:{color}">online</text></g>'
        )
    note = anim.appear(start + 2.6)
    parts.append(
        f'<text class="muted {note}" x="40" y="330">Each spectrometer runs in its own process, '
        "pinned to one CPU core, so all eight read in parallel</text>"
    )
    return "".join(parts)


def scene_reference(anim, start, data) -> str:
    box, xlim, ylim = PLOT_BOX, (340, 1020), (0, 36_000)
    xs = WAVELENGTHS[::SPECTRUM_STEP]
    reference = source(TRACKED_CHANNEL)[::SPECTRUM_STEP]
    measured = data.first_spectrum[::SPECTRUM_STEP]
    color = COLORS[TRACKED_CHANNEL]
    dip = DIP_CENTERS[TRACKED_CHANNEL]
    dip_x = to_x(dip, box, xlim)
    dip_y = to_y(float(measured[np.argmin(np.abs(xs - dip))]), box, ylim)
    ref_label, sample_label = anim.appear(start + 1.2), anim.appear(start + 2.6)
    muted = "var(--muted)"
    return (
        x_axis(box, xlim, range(400, 1001, 100), "wavelength (nm)")
        + curve(anim, xs, reference, box, xlim, ylim, muted, start + 0.3, start + 1.3, 2)
        + curve(anim, xs, measured, box, xlim, ylim, color, start + 1.5, start + 2.7, 2.4)
        + f'<text class="muted {ref_label}" x="470" y="150">reference (no sample)</text>'
        + f'<text class="{sample_label}" x="{dip_x:.1f}" y="{dip_y + 28:.1f}" '
        f'text-anchor="middle" style="fill:{color}">the sample\'s dip</text>'
    )


def scene_normalize(anim, start, data) -> str:
    box, xlim, ylim = PLOT_BOX, (340, 1020), (64, 108)
    xs = WAVELENGTHS[::SPECTRUM_STEP]
    parts = [x_axis(box, xlim, range(400, 1001, 100), "wavelength (nm)")]
    for channel in range(8):
        begin = start + 0.3 + channel * 0.25
        ys = data.first_normalized[channel][::SPECTRUM_STEP]
        parts.append(curve(anim, xs, ys, box, xlim, ylim, COLORS[channel], begin, begin + 1.2, 2))
    note = anim.appear(start + 2.6)
    parts.append(
        f'<text class="muted {note}" x="66" y="150">'
        "sample ÷ reference, smoothed: one dip per fiber</text>"
    )
    return "".join(parts)


def scene_track(anim, start, data) -> str:
    center = DIP_CENTERS[TRACKED_CHANNEL]
    box, xlim, ylim = PLOT_BOX, (center - 100, center + 100), (64, 104)
    mask = (WAVELENGTHS > xlim[0]) & (WAVELENGTHS < xlim[1])
    xs = WAVELENGTHS[mask][::2]
    bound_index = round(WASH_START / SAMPLE_SECONDS)
    baseline = data.centroids[TRACKED_CHANNEL][0]
    shifted = data.centroids[TRACKED_CHANNEL][bound_index]
    shift = shifted - baseline
    x_base, x_now = to_x(baseline, box, xlim), to_x(shifted, box, xlim)
    color = COLORS[TRACKED_CHANNEL]
    move = anim.slide(start + 1.0, start + 2.6, x_base - x_now)
    label = anim.appear(start + 2.7)
    first = path(xs, data.first_normalized[TRACKED_CHANNEL][mask][::2], box, xlim, ylim)
    bound = path(xs, data.bound_normalized[mask][::2], box, xlim, ylim)
    bottom = box[1] + box[3]
    return (
        x_axis(box, xlim, range((center - 80) // 20 * 20 + 20, center + 100, 40), "wavelength (nm)")
        + '<text class="muted" x="66" y="150">FFT cross-correlation, 16× upsampled</text>'
        + '<text class="muted" x="66" y="168">finds the shift to a fraction of a pixel</text>'
        + f'<path class="curve" d="{first}" style="stroke:var(--muted);stroke-width:2"/>'
        + f'<line class="marker" x1="{x_base:.1f}" y1="190" x2="{x_base:.1f}" y2="{bottom}"/>'
        + f'<g class="{move}"><path class="curve" d="{bound}" style="stroke:{color};stroke-width:2.6"/>'
        f'<line class="marker" x1="{x_now:.1f}" y1="190" x2="{x_now:.1f}" y2="{bottom}" '
        f'style="stroke:{color}"/></g>'
        + f'<g class="{label}"><rect class="pill" x="{x_now + 12:.1f}" y="196" width="134" '
        f'height="30" rx="15"/><text class="strong" x="{x_now + 79:.1f}" y="216" '
        f'text-anchor="middle">Δλ = +{shift:.2f} nm</text></g>'
    )


def scene_time(anim, start, data) -> str:
    shifts = [s - s[0] for s in data.smoothed]
    box, xlim = (70, 150, 670, 180), (0, END)
    ylim = (-1, max(float(s.max()) for s in shifts) * 1.08)
    x0, y0, w, h = box
    parts = []
    edges = [0, ASSOCIATION_START, WASH_START, END]
    for index, (well, name, _) in enumerate(PHASES):
        left, right = to_x(edges[index], box, xlim), to_x(edges[index + 1], box, xlim)
        tint = "band" if index == 1 else "bandoff"
        parts.append(
            f'<rect class="{tint}" x="{left:.1f}" y="{y0}" width="{right - left:.1f}" height="{h}"/>'
        )
        parts.append(f'<text class="label" x="{left + 8:.1f}" y="{y0 + 16}">{well} · {name}</text>')
    parts.append(y_axis(box, ylim, range(0, int(ylim[1]) + 1, 5), "Δλ (nm)"))
    parts.append(x_axis(box, xlim, range(0, END + 1, 60), "time (s)"))
    for channel in range(8):
        xs, ys = data.times[::TIME_STEP], shifts[channel][::TIME_STEP]
        parts.append(
            curve(anim, xs, ys, box, xlim, ylim, COLORS[channel], start + 0.3, start + 3.4, 2.2)
        )
    return "".join(parts)


def fit_rates(data) -> SimpleNamespace:
    """Fit binding and release the way FiberX's analysis tab does."""
    times, centroids = data.times, data.centroids[FIT_CHANNEL]
    on = (times >= ASSOCIATION_START) & (times <= WASH_START)
    off = times >= WASH_START
    x_on, y_on = times[on] - ASSOCIATION_START, centroids[on] - centroids[on][0]
    x_off, y_off = times[off] - WASH_START, centroids[off] - centroids[off][0]
    fitter = CurveFitter()
    with np.errstate(over="ignore"):
        (_, k_on), fit_on = fitter.fit_on(x_on, y_on)
        (_, k_off), fit_off = fitter.fit_off(x_off, y_off)
    return SimpleNamespace(
        k_on=k_on,
        k_off=k_off,
        xs=np.concatenate([x_on, x_off + x_on[-1]]),
        ys=np.concatenate([y_on, y_off + fit_on[-1]]),
        fit_on=(x_on, fit_on),
        fit_off=(x_off + x_on[-1], fit_off + fit_on[-1]),
    )


def scene_fit(anim, start, data) -> str:
    fit = fit_rates(data)
    box, xlim = (70, 150, 500, 180), (0, float(fit.xs[-1]))
    ylim = (-1, float(fit.ys.max()) * 1.1)
    color = COLORS[FIT_CHANNEL]
    accent = "var(--accent)"
    parts = [
        y_axis(box, ylim, range(0, int(ylim[1]) + 1, 5), "Δλ (nm)"),
        x_axis(box, xlim, range(0, int(xlim[1]) + 1, 60), "time since antigen (s)"),
    ]
    x_on, y_on = fit.fit_on
    x_off, y_off = fit.fit_off
    parts.append(
        curve(anim, x_on[::5], y_on[::5], box, xlim, ylim, accent, start + 0.8, start + 2.0, 2.4)
    )
    parts.append(
        curve(anim, x_off[::5], y_off[::5], box, xlim, ylim, accent, start + 2.0, start + 2.7, 2.4)
    )
    dots = anim.appear(start + 0.3)
    parts.append(f'<g class="{dots}">')
    for x, y in zip(fit.xs[::30], fit.ys[::30], strict=True):
        parts.append(
            f'<circle class="point" cx="{to_x(x, box, xlim):.1f}" cy="{to_y(y, box, ylim):.1f}" '
            f'r="3.4" style="fill:{color}"/>'
        )
    parts.append("</g>")
    card = anim.appear(start + 2.6)
    parts.append(
        f'<g class="{card}"><rect class="row" x="600" y="160" width="160" height="96" rx="10"/>'
        f'<text class="muted" x="616" y="186">association</text>'
        f'<text class="strong" x="616" y="206">k = {fit.k_on:.3f} s⁻¹</text>'
        f'<text class="muted" x="616" y="230">dissociation</text>'
        f'<text class="strong" x="616" y="250">k = {fit.k_off:.3f} s⁻¹</text></g>'
    )
    return "".join(parts)


def rail(anim) -> str:
    left, right, y = 48, 752, 40
    gap = (right - left) / (len(STEPS) - 1)
    frames = []
    for index in range(len(STEPS)):
        at = index * SCENE_SECONDS
        frames.append(
            f"{anim.pct(at + 0.4)},{anim.pct(at + SCENE_SECONDS)}{{stroke-dashoffset:{1 - index / 6:.4f}}}"
        )
    fill = anim.keyframes(f"0%{{stroke-dashoffset:1}}{''.join(frames)}")
    parts = [
        f'<line class="rail" x1="{left}" y1="{y}" x2="{right}" y2="{y}"/>',
        f'<line class="fill {fill}" pathLength="1" x1="{left}" y1="{y}" x2="{right}" y2="{y}"/>',
    ]
    for index, label in enumerate(STEPS):
        x = left + index * gap
        start, end = index * SCENE_SECONDS, (index + 1) * SCENE_SECONDS
        now, done = anim.between(start, end - 0.05), anim.appear(end - 0.05)
        parts.append(
            f'<circle class="dot" cx="{x:.1f}" cy="{y}" r="11"/>'
            f'<text class="num" x="{x:.1f}" y="{y + 4}" text-anchor="middle">{index + 1}</text>'
            f'<g class="{now}"><circle class="nowdisc" cx="{x:.1f}" cy="{y}" r="11"/>'
            f'<text class="nownum" x="{x:.1f}" y="{y + 4}" text-anchor="middle">{index + 1}</text></g>'
        )
        if index < len(STEPS) - 1:
            parts.append(
                f'<g class="{done}"><circle class="okdisc" cx="{x:.1f}" cy="{y}" r="11"/>'
                f'<path class="tick" d="M{x - 4.5:.1f},{y} l3,3.2 l6,-6.4"/></g>'
            )
        parts.append(
            f'<text class="label" x="{x:.1f}" y="{y + 30}" text-anchor="middle">{label}</text>'
        )
    return "".join(parts)


TITLES = [
    "You plan the assay on the plate",
    "Eight spectrometers come online",
    "A reference first, then the sample",
    "Dividing by the reference leaves the dip",
    "FiberX tracks how far the dip moves",
    "Every channel, live, every 200 ms",
    "Binding and release, fitted",
]

BASE_CSS = """
svg{--bg:#fff;--ink:#111827;--muted:#6B7280;--line:#E5E7EB;--wash:#F4F5F7;--accent:#2563EB;
--soft:#EFF6FF;--ok:#0D9488;--on:#fff}
@media (prefers-color-scheme:dark){svg{--bg:#121214;--ink:#ECECEF;--muted:#A1A1AA;--line:#34343A;
--wash:#1E1E22;--accent:#60A5FA;--soft:#172236;--ok:#22B3A1;--on:#121214}}
text{font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
font-size:14px;fill:var(--ink)}
.title{font-size:20px;font-weight:650}.strong{font-weight:650}.muted,.label,.num{fill:var(--muted)}
.label,.num{font-size:12px}.num,.nownum{font-weight:600;font-size:12px}.nownum{fill:var(--on)}
.card{fill:var(--bg);stroke:var(--line)}.rail,.fill{fill:none;stroke:var(--line);stroke-width:3}
.fill{stroke:var(--ok);stroke-dasharray:1}.dot{fill:var(--bg);stroke:var(--line);stroke-width:2}
.nowdisc{fill:var(--accent)}.okdisc{fill:var(--ok)}
.tick{fill:none;stroke:var(--on);stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round}
.axis{stroke:var(--line);stroke-width:1.5}.curve{fill:none;stroke-linecap:round;stroke-linejoin:round;
stroke-dasharray:1}.well{fill:var(--bg);stroke:var(--line);stroke-width:1.5}.wellon{fill:var(--accent)}
.row{fill:var(--wash)}.chip{fill:var(--bg);stroke:var(--line)}.spent{fill:var(--line)}
.pill{fill:var(--soft)}.marker{stroke:var(--muted);stroke-width:1.4;
stroke-dasharray:4 4}.band{fill:var(--soft)}.bandoff{fill:var(--wash)}
.grid{stroke:var(--line);stroke-width:1;stroke-dasharray:2 4}.point{stroke:var(--bg);stroke-width:1.5}
"""


def build_svg(data) -> str:
    anim = Animation()
    builders = [
        lambda s: scene_plan(anim, s),
        lambda s: scene_connect(anim, s),
        lambda s: scene_reference(anim, s, data),
        lambda s: scene_normalize(anim, s, data),
        lambda s: scene_track(anim, s, data),
        lambda s: scene_time(anim, s, data),
        lambda s: scene_fit(anim, s, data),
    ]
    scenes = []
    for index, build in enumerate(builders):
        start = index * SCENE_SECONDS
        visible = anim.scene(start, start + SCENE_SECONDS)
        scenes.append(
            f'<g class="{visible}"><text class="title" x="40" y="118">{TITLES[index]}</text>'
            f"{build(start)}</g>"
        )
    body = rail(anim) + "".join(scenes)
    label = (
        "How an assay runs in FiberX, step by step: plan, connect, reference, normalize, "
        "track, time series and fit, drawn by FiberX's own code from simulated spectra"
    )
    css = BASE_CSS.replace("\n", "") + "".join(anim.css)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-label="{label}"><title>{label}</title><style>{css}</style>'
        f'<rect class="card" x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="12"/>'
        f"{body}</svg>"
    )


def main() -> None:
    out = Path(sys.argv[1])
    out.write_text(build_svg(run_assay()), encoding="utf-8")


if __name__ == "__main__":
    main()
