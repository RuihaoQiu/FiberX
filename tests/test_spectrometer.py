from __future__ import annotations

from ctypes import c_double, c_int
from queue import Queue
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import numpy as np
import pytest

import spectrometer
from spectrometer import (
    CHANNEL_SERIAL_NUMBERS,
    DeviceInfo,
    SeaSdkError,
    SignalGenerator,
    Spectrum,
    SpectrometerNotFoundError,
)


def make_generator(
    *, device_count: int = 2, allow_missing: bool = False
) -> SignalGenerator:
    """Create an uninitialized generator for tests that need no hardware."""
    generator = SignalGenerator.__new__(SignalGenerator)
    generator.device_count = device_count
    generator.int_time_1 = 1_000
    generator.int_time_2 = 2_000
    generator.integration_times = (
        [1_000, 2_000] + [1_000] * device_count
    )[:device_count]
    generator.channel_serial_numbers = list(CHANNEL_SERIAL_NUMBERS[:device_count])
    generator.allow_missing = allow_missing
    generator._workers = []
    generator._workers_by_channel = {}
    generator._closed = False
    return generator


def make_device_info(channel_index: int = 0) -> DeviceInfo:
    return DeviceInfo(
        channel_index=channel_index,
        local_sdk_index=0,
        model="test-model",
        serial_number=f"serial-{channel_index}",
        pixel_count=3,
        wavelengths=np.array([400.0, 500.0, 600.0]),
        physical_core_index=channel_index,
        affinity_mask=1 << channel_index,
        process_id=100 + channel_index,
    )


def test_device_channel_number_is_one_based() -> None:
    assert make_device_info(channel_index=3).channel_number == 4


@pytest.mark.parametrize("device_count", [0, -1, -100])
def test_device_count_must_be_positive(device_count: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        SignalGenerator._validate_device_count(device_count)


def test_device_count_accepts_integer_strings() -> None:
    assert SignalGenerator._validate_device_count("8") == 8


def test_default_integration_times_preserve_legacy_channels() -> None:
    generator = make_generator(device_count=4)

    integration_times = generator._build_integration_times(None)

    assert integration_times == [1_000, 2_000, 1_000, 1_000]


def test_integration_time_count_must_match_device_count() -> None:
    generator = make_generator(device_count=3)

    with pytest.raises(ValueError, match="one integration time per device"):
        generator._build_integration_times([40_000, 40_000])


def test_explicit_integration_times_are_copied_as_integers() -> None:
    generator = make_generator(device_count=3)

    integration_times = generator._build_integration_times([10.9, 20, "30"])

    assert integration_times == [10, 20, 30]


def test_default_channel_serial_numbers_are_ordered() -> None:
    assert CHANNEL_SERIAL_NUMBERS == tuple(
        f"MDG~I400933{suffix}" for suffix in range(14, 22)
    )


def test_serial_mapping_uses_the_first_serials_for_fewer_channels() -> None:
    generator = make_generator(device_count=3)

    serial_numbers = generator._build_serial_numbers(CHANNEL_SERIAL_NUMBERS)

    assert serial_numbers == list(CHANNEL_SERIAL_NUMBERS[:3])


def test_serial_mapping_can_be_disabled_for_discovery() -> None:
    generator = make_generator(device_count=3)

    assert generator._build_serial_numbers(None) == [None, None, None]


def test_serial_mapping_requires_enough_unique_serials() -> None:
    generator = make_generator(device_count=3)

    with pytest.raises(ValueError, match="at least one serial number per device"):
        generator._build_serial_numbers(["serial-1", "serial-2"])
    with pytest.raises(ValueError, match="must be unique"):
        generator._build_serial_numbers(["serial-1", "serial-1", "serial-3"])


def test_generator_rejects_more_devices_than_physical_cores(monkeypatch) -> None:
    generator = make_generator(device_count=2)
    monkeypatch.setattr(spectrometer, "get_physical_core_masks", lambda: [1])

    with pytest.raises(RuntimeError, match="Need 2 physical cores; found 1"):
        generator._start_workers()


def test_generator_can_skip_disconnected_mapped_channels(monkeypatch) -> None:
    generator = make_generator(device_count=4, allow_missing=True)
    generator.channel_serial_numbers = [f"serial-{index}" for index in range(4)]
    monkeypatch.setattr(
        spectrometer,
        "get_physical_core_masks",
        lambda: [1, 2, 4, 8],
    )

    def start_worker(config):
        if config.channel_index in {1, 3}:
            raise SpectrometerNotFoundError("not connected")
        return SimpleNamespace(device=make_device_info(config.channel_index))

    monkeypatch.setattr(generator, "_start_worker", start_worker)

    generator._start_workers()

    assert [worker.device.channel_index for worker in generator._workers] == [0, 2]


def test_generator_still_requires_one_connected_channel(monkeypatch) -> None:
    generator = make_generator(device_count=2, allow_missing=True)
    monkeypatch.setattr(spectrometer, "get_physical_core_masks", lambda: [1, 2])
    monkeypatch.setattr(
        generator,
        "_start_worker",
        MagicMock(side_effect=SpectrometerNotFoundError("not connected")),
    )

    with pytest.raises(SpectrometerNotFoundError, match="No mapped"):
        generator._start_workers()


def test_worker_rejects_an_invalid_device_index() -> None:
    generator = make_generator(device_count=2)

    with pytest.raises(IndexError, match="Invalid device index"):
        generator._worker(2)


def test_worker_reports_a_disconnected_channel() -> None:
    generator = make_generator(device_count=2)

    with pytest.raises(SpectrometerNotFoundError, match="Channel 2"):
        generator._worker(1)


def test_worker_rejects_calls_after_close() -> None:
    generator = make_generator()
    generator._closed = True

    with pytest.raises(RuntimeError, match="closed"):
        generator._worker(0)


def test_get_response_returns_a_successful_payload() -> None:
    response_queue = Queue()
    response_queue.put(("ready", {"serial": "123"}))

    phase, payload = SignalGenerator._get_response(response_queue, 0, timeout=0.1)

    assert phase == "ready"
    assert payload == {"serial": "123"}


def test_get_response_converts_worker_errors_to_seasdk_errors() -> None:
    response_queue = Queue()
    response_queue.put(("error", "USB read failed"))

    with pytest.raises(SeaSdkError, match="Channel 2: USB read failed"):
        SignalGenerator._get_response(response_queue, 1, timeout=0.1)


def test_get_response_reports_timeouts() -> None:
    with pytest.raises(TimeoutError, match="Channel 3 did not respond"):
        SignalGenerator._get_response(Queue(), 2, timeout=0.001)


def test_receive_rejects_an_unexpected_worker_response() -> None:
    generator = make_generator(device_count=1)
    generator.integration_times = [40_000]
    response_queue = Queue()
    response_queue.put(("unexpected", None))
    worker = SimpleNamespace(
        response_queue=response_queue,
        device=make_device_info(),
    )

    with pytest.raises(SeaSdkError, match="expected 'spectrum', received 'unexpected'"):
        generator._receive(worker, "spectrum")


def test_close_is_idempotent_and_releases_worker_queues() -> None:
    generator = make_generator(device_count=1)
    process = MagicMock()
    process.is_alive.side_effect = [True, False]
    command_queue = MagicMock()
    response_queue = MagicMock()
    generator._workers = [
        SimpleNamespace(
            process=process,
            command_queue=command_queue,
            response_queue=response_queue,
        )
    ]

    generator.close_spectrometers()
    generator.close_spectrometers()

    command_queue.put.assert_called_once_with(("close", None))
    process.join.assert_called_once_with(timeout=5)
    process.terminate.assert_not_called()
    command_queue.close.assert_called_once_with()
    response_queue.close.assert_called_once_with()


def test_close_terminates_a_worker_that_does_not_exit() -> None:
    generator = make_generator(device_count=1)
    process = MagicMock()
    process.is_alive.side_effect = [True, True]
    generator._workers = [
        SimpleNamespace(
            process=process,
            command_queue=MagicMock(),
            response_queue=MagicMock(),
        )
    ]

    generator.close_spectrometers()

    process.terminate.assert_called_once_with()
    assert process.join.call_args_list == [call(timeout=5), call(timeout=2)]


def test_device_index_is_unavailable_before_a_device_is_claimed() -> None:
    device = spectrometer._SeaSdkDevice.__new__(spectrometer._SeaSdkDevice)
    device._index = None

    with pytest.raises(RuntimeError, match="No spectrometer has been claimed"):
        _ = device.index


def test_claim_reports_when_no_spectrometer_can_be_opened(monkeypatch) -> None:
    device = spectrometer._SeaSdkDevice.__new__(spectrometer._SeaSdkDevice)
    monkeypatch.setattr(device, "_try_open", lambda _: False)

    with pytest.raises(SeaSdkError, match="No unowned spectrometer"):
        device.claim(set(), scan_limit=8)


def test_claim_skips_devices_until_the_target_serial_is_found(monkeypatch) -> None:
    device = spectrometer._SeaSdkDevice.__new__(spectrometer._SeaSdkDevice)
    device._index = None
    serials_by_index = {
        0: "MDG~I40093317",
        1: "MDG~I40093316",
    }
    closed_indices = []

    def try_open(index):
        device._index = index
        return True

    def read_text(function_name):
        if function_name == "seasdk_get_serial_number":
            return serials_by_index[device.index]
        return "XS13496"

    def close():
        closed_indices.append(device.index)
        device._index = None

    monkeypatch.setattr(device, "_try_open", try_open)
    monkeypatch.setattr(device, "_read_text", read_text)
    monkeypatch.setattr(device, "close", close)

    model, serial_number = device.claim(
        set(),
        scan_limit=2,
        target_serial_number="MDG~I40093316",
    )

    assert model == "XS13496"
    assert serial_number == "MDG~I40093316"
    assert device.index == 1
    assert closed_indices == [0]


def test_configure_rejects_an_invalid_spectrum_length() -> None:
    device = spectrometer._SeaSdkDevice.__new__(spectrometer._SeaSdkDevice)
    device._index = 0
    device._error = c_int()
    device._dll = SimpleNamespace(
        seasdk_set_integration_time_microsec=MagicMock(),
        seasdk_get_formatted_spectrum_length=MagicMock(return_value=0),
    )

    with pytest.raises(SeaSdkError, match="Invalid spectrum length: 0"):
        device.configure(40_000)


def test_read_rejects_an_incomplete_spectrum() -> None:
    device = spectrometer._SeaSdkDevice.__new__(spectrometer._SeaSdkDevice)
    device._index = 0
    device._error = c_int()
    device._pixel_count = 3
    device._intensity_buffer = (c_double * 3)(1.0, 2.0, 3.0)
    device._dll = SimpleNamespace(
        seasdk_get_formatted_spectrum=MagicMock(return_value=2)
    )

    with pytest.raises(SeaSdkError, match="Expected 3 intensities, received 2"):
        device.read_spectrum()


def test_read_returns_an_independent_numpy_array() -> None:
    device = spectrometer._SeaSdkDevice.__new__(spectrometer._SeaSdkDevice)
    device._index = 0
    device._error = c_int()
    device._pixel_count = 3
    device._intensity_buffer = (c_double * 3)(1.0, 2.0, 3.0)
    device._dll = SimpleNamespace(
        seasdk_get_formatted_spectrum=MagicMock(return_value=3)
    )

    spectrum = device.read_spectrum()
    device._intensity_buffer[0] = 99.0

    np.testing.assert_array_equal(spectrum, [1.0, 2.0, 3.0])


def test_spectrum_records_acquisition_metadata() -> None:
    values = np.array([1.0, 2.0, 3.0])

    spectrum = Spectrum(channel_index=4, values=values, acquisition_seconds=0.08)

    assert spectrum.channel_index == 4
    assert spectrum.values is values
    assert spectrum.acquisition_seconds == pytest.approx(0.08)
