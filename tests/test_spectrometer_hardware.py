from __future__ import annotations

import os
from time import perf_counter

import numpy as np
import pytest

from fiberx.spectrometer import DEVICE_COUNT, SeaSdkError, SignalGenerator

RUN_HARDWARE_TESTS = os.getenv("RUN_SPECTROMETER_HARDWARE") == "1"
INTEGRATION_TIME_US = 40_000
TIMING_CYCLES = 15
STRESS_CYCLES = 25
MAX_P95_CYCLE_MS = float(os.getenv("SPECTROMETER_MAX_P95_MS", "150"))
MIN_SIGNAL_RANGE = float(os.getenv("SPECTROMETER_MIN_SIGNAL_RANGE", "5"))

EXPECTED_SERIAL_NUMBERS = (
    "MDG~I40093314",
    "MDG~I40093315",
    "MDG~I40093316",
    "MDG~I40093317",
    "MDG~I40093318",
    "MDG~I40093319",
    "MDG~I40093320",
    "MDG~I40093321",
)

pytestmark = [
    pytest.mark.hardware,
    pytest.mark.skipif(
        not RUN_HARDWARE_TESTS,
        reason="set RUN_SPECTROMETER_HARDWARE=1 to use connected spectrometers",
    ),
]


@pytest.fixture(scope="module")
def spectrometers() -> SignalGenerator:
    """Open all eight devices using the production channel-to-serial mapping."""
    try:
        generator = SignalGenerator(
            integration_times=[INTEGRATION_TIME_US] * DEVICE_COUNT,
        )
    except SeaSdkError as exc:
        pytest.fail(f"Could not open the mapped spectrometers: {exc}")

    yield generator
    generator.close_spectrometers()


def test_expected_meters_are_connected(spectrometers: SignalGenerator) -> None:
    connected = set(spectrometers.serial_numbers)
    expected = set(EXPECTED_SERIAL_NUMBERS)
    missing = expected - connected
    unexpected = connected - expected

    print("\nConnected meters:")
    for device in spectrometers.devices:
        print(
            f"  channel={device.channel_number} serial={device.serial_number} "
            f"model={device.model} core={device.physical_core_index + 1}"
        )
    print(f"Missing meters: {sorted(missing) or 'none'}")
    print(f"Unexpected meters: {sorted(unexpected) or 'none'}")

    assert len(connected) == len(spectrometers.serial_numbers), (
        "SeaSDK assigned the same physical meter to more than one channel"
    )
    assert not missing, f"Disconnected meters: {sorted(missing)}"
    assert not unexpected, f"Unrecognized meters: {sorted(unexpected)}"
    assert spectrometers.serial_numbers == list(EXPECTED_SERIAL_NUMBERS)


def test_each_meter_has_a_dedicated_process_and_core(
    spectrometers: SignalGenerator,
) -> None:
    assignments = spectrometers.core_assignments
    process_ids = {assignment["process_id"] for assignment in assignments}
    physical_cores = {assignment["physical_core"] for assignment in assignments}

    assert len(process_ids) == spectrometers.detected_device_count
    assert len(physical_cores) == spectrometers.detected_device_count


def test_each_meter_generates_a_normal_signal(
    spectrometers: SignalGenerator,
) -> None:
    spectra = spectrometers.generate_all_y()

    print("\nSignal summary:")
    for device, wavelengths, values in zip(
        spectrometers.devices,
        spectrometers.wavelengths,
        spectra,
        strict=True,
    ):
        signal_range = float(np.ptp(values))
        print(
            f"  serial={device.serial_number} pixels={values.size} "
            f"min={np.min(values):.1f} mean={np.mean(values):.1f} "
            f"max={np.max(values):.1f} range={signal_range:.1f}"
        )

        assert values.ndim == 1
        assert values.size == device.pixel_count
        assert wavelengths.size == device.pixel_count
        assert np.all(np.isfinite(values)), "signal contains NaN or infinity"
        assert np.all(np.isfinite(wavelengths)), "wavelengths contain invalid values"
        assert np.all(np.diff(wavelengths) > 0), "wavelengths are not increasing"
        assert np.all(values >= 0), "signal contains negative intensity"
        assert signal_range >= MIN_SIGNAL_RANGE, "signal is flat or unresponsive"


def test_parallel_acquisition_is_within_time_limit(
    spectrometers: SignalGenerator,
) -> None:
    for _ in range(3):
        spectrometers.generate_all_y()

    cycle_times_ms = []
    for _ in range(TIMING_CYCLES):
        started = perf_counter()
        spectrometers.generate_all_y()
        cycle_times_ms.append((perf_counter() - started) * 1_000)

    p95_ms = float(np.percentile(cycle_times_ms, 95))
    print(
        "\nParallel timing: "
        f"mean={np.mean(cycle_times_ms):.2f} ms, "
        f"p95={p95_ms:.2f} ms, "
        f"min={np.min(cycle_times_ms):.2f} ms, "
        f"max={np.max(cycle_times_ms):.2f} ms"
    )

    assert p95_ms <= MAX_P95_CYCLE_MS, (
        f"p95 acquisition time {p95_ms:.2f} ms exceeds {MAX_P95_CYCLE_MS:.2f} ms"
    )


def test_repeated_acquisition_has_no_errors(
    spectrometers: SignalGenerator,
) -> None:
    for cycle in range(1, STRESS_CYCLES + 1):
        spectra = spectrometers.generate_all_y()
        assert len(spectra) == spectrometers.detected_device_count
        for channel, values in enumerate(spectra, start=1):
            assert values.size == spectrometers.pixels[channel - 1], (
                f"channel {channel} returned the wrong pixel count on cycle {cycle}"
            )
            assert np.all(np.isfinite(values)), (
                f"channel {channel} returned invalid values on cycle {cycle}"
            )


def test_integration_time_can_be_changed_and_restored(
    spectrometers: SignalGenerator,
) -> None:
    temporary_integration_time_us = 20_000
    try:
        spectrometers.set_integration_time(0, temporary_integration_time_us)
        values = spectrometers.generate_y(0)
        assert values.size == spectrometers.pixels[0]
        assert np.all(np.isfinite(values))
    finally:
        spectrometers.set_integration_time(0, INTEGRATION_TIME_US)
