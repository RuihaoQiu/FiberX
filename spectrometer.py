"""Parallel acquisition for multiple SeaSDK spectrometers.

Each device runs in its own process because SeaSDK keeps process-global state and
is not thread-safe. The parent process owns no DLL state; it only coordinates the
workers and returns NumPy arrays to callers.
"""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Sequence
from ctypes import (
    POINTER,
    Structure,
    Union,
    byref,
    c_byte,
    c_char,
    c_double,
    c_int,
    c_size_t,
    c_ulong,
    c_ulonglong,
    c_ushort,
    c_void_p,
    cdll,
    create_string_buffer,
    sizeof,
)
from dataclasses import dataclass
from multiprocessing import freeze_support, get_context
from queue import Empty
from time import perf_counter
from typing import Any

import numpy as np


DEVICE_COUNT = 8
CHANNEL_SERIAL_NUMBERS = tuple(
    f"MDG~I400933{serial_suffix}" for serial_suffix in range(14, 22)
)
STARTUP_TIMEOUT_SECONDS = 20.0
RESPONSE_TIMEOUT_SECONDS = 10.0

_READ = "read"
_SET_INTEGRATION = "set_integration"
_CLOSE = "close"
_READY = "ready"
_SPECTRUM = "spectrum"
_INTEGRATION_SET = "integration_set"
_MISSING = "missing"
_ERROR = "error"


def resource_path(relative_path: str) -> str:
    """Resolve a bundled resource in development and PyInstaller builds."""
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


class SeaSdkError(RuntimeError):
    """Report a SeaSDK operation that could not be completed."""


class SpectrometerNotFoundError(SeaSdkError):
    """Report a mapped spectrometer that is not currently connected."""


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    channel_index: int
    local_sdk_index: int
    model: str
    serial_number: str
    pixel_count: int
    wavelengths: np.ndarray
    physical_core_index: int
    affinity_mask: int
    process_id: int

    @property
    def channel_number(self) -> int:
        return self.channel_index + 1


@dataclass(frozen=True, slots=True)
class Spectrum:
    channel_index: int
    values: np.ndarray
    acquisition_seconds: float


@dataclass(frozen=True, slots=True)
class _WorkerConfig:
    channel_index: int
    core_mask: int
    excluded_serials: tuple[str, ...]
    target_serial_number: str | None
    integration_time_us: int
    scan_limit: int
    dll_path: str


@dataclass(slots=True)
class _WorkerClient:
    process: Any
    command_queue: Any
    response_queue: Any
    device: DeviceInfo


class _CacheDescriptor(Structure):
    _fields_ = [
        ("level", c_byte),
        ("associativity", c_byte),
        ("line_size", c_ushort),
        ("size", c_ulong),
        ("type", c_int),
    ]


class _ProcessorInformation(Union):
    _fields_ = [
        ("processor_core", c_byte),
        ("numa_node", c_ulong),
        ("cache", _CacheDescriptor),
        ("reserved", c_ulonglong * 2),
    ]


class _LogicalProcessorInformation(Structure):
    _fields_ = [
        ("processor_mask", c_size_t),
        ("relationship", c_int),
        ("information", _ProcessorInformation),
    ]


def get_physical_core_masks() -> list[int]:
    """Return one affinity mask for each physical processor core."""
    if os.name != "nt":
        return [1 << index for index in range(os.cpu_count() or 1)]

    kernel32 = ctypes.windll.kernel32
    get_processor_info = kernel32.GetLogicalProcessorInformation
    get_processor_info.argtypes = [
        POINTER(_LogicalProcessorInformation),
        POINTER(c_ulong),
    ]
    get_processor_info.restype = c_int

    byte_count = c_ulong()
    get_processor_info(None, byref(byte_count))
    if byte_count.value == 0:
        raise ctypes.WinError()

    item_count = byte_count.value // sizeof(_LogicalProcessorInformation)
    processor_info = (_LogicalProcessorInformation * item_count)()
    if not get_processor_info(processor_info, byref(byte_count)):
        raise ctypes.WinError()

    relation_processor_core = 0
    masks = [
        int(item.processor_mask)
        for item in processor_info
        if item.relationship == relation_processor_core
    ]
    if not masks:
        raise RuntimeError("Windows did not report any physical processor cores")
    return masks


# Kept for the existing standalone probe.
physical_core_masks = get_physical_core_masks


def _pin_current_process(core_mask: int) -> None:
    if os.name != "nt":
        return

    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = c_void_p
    kernel32.SetProcessAffinityMask.argtypes = [c_void_p, c_size_t]
    kernel32.SetProcessAffinityMask.restype = c_int

    process = kernel32.GetCurrentProcess()
    if not kernel32.SetProcessAffinityMask(process, c_size_t(core_mask)):
        raise ctypes.WinError()


def _bind_seasdk_functions(dll: Any) -> None:
    error_pointer = POINTER(c_int)
    text_buffer = POINTER(c_char)
    double_buffer = POINTER(c_double)

    dll.seasdk_open_spectrometer.argtypes = [c_int, error_pointer]
    dll.seasdk_open_spectrometer.restype = c_int
    dll.seasdk_close_spectrometer.argtypes = [c_int, error_pointer]
    dll.seasdk_close_spectrometer.restype = c_int
    dll.seasdk_get_model.argtypes = [c_int, error_pointer, text_buffer, c_int]
    dll.seasdk_get_model.restype = c_int
    dll.seasdk_get_serial_number.argtypes = [
        c_int,
        error_pointer,
        text_buffer,
        c_int,
    ]
    dll.seasdk_get_serial_number.restype = c_int
    dll.seasdk_set_integration_time_microsec.argtypes = [
        c_int,
        error_pointer,
        c_ulong,
    ]
    dll.seasdk_set_integration_time_microsec.restype = None
    dll.seasdk_get_formatted_spectrum_length.argtypes = [c_int, error_pointer]
    dll.seasdk_get_formatted_spectrum_length.restype = c_int
    dll.seasdk_get_wavelengths.argtypes = [
        c_int,
        error_pointer,
        double_buffer,
        c_int,
    ]
    dll.seasdk_get_wavelengths.restype = c_int
    dll.seasdk_get_formatted_spectrum.argtypes = [
        c_int,
        error_pointer,
        double_buffer,
        c_int,
    ]
    dll.seasdk_get_formatted_spectrum.restype = c_int


class _SeaSdkDevice:
    """Own one DLL instance and one physical spectrometer in a worker process."""

    def __init__(self, dll_path: str) -> None:
        self._dll = cdll.LoadLibrary(dll_path)
        _bind_seasdk_functions(self._dll)
        self._error = c_int()
        self._index: int | None = None
        self._pixel_count = 0
        self._intensity_buffer: Any = None

    @property
    def index(self) -> int:
        if self._index is None:
            raise RuntimeError("No spectrometer has been claimed")
        return self._index

    def claim(
        self,
        excluded_serials: set[str],
        scan_limit: int,
        target_serial_number: str | None = None,
    ) -> tuple[str, str]:
        for candidate_index in range(scan_limit):
            if not self._try_open(candidate_index):
                continue

            serial_number = self._read_text("seasdk_get_serial_number")
            if serial_number in excluded_serials or (
                target_serial_number is not None
                and serial_number != target_serial_number
            ):
                self.close()
                continue

            model = self._read_text("seasdk_get_model")
            return model, serial_number

        if target_serial_number is not None:
            raise SpectrometerNotFoundError(
                f"Spectrometer {target_serial_number} could not be opened"
            )
        raise SpectrometerNotFoundError("No unowned spectrometer could be opened")

    def configure(self, integration_time_us: int) -> np.ndarray:
        self.set_integration_time(integration_time_us)
        self._reset_error()
        pixel_count = self._dll.seasdk_get_formatted_spectrum_length(
            self.index, byref(self._error)
        )
        self._raise_for_error("Reading spectrum length")
        if pixel_count <= 0:
            raise SeaSdkError(f"Invalid spectrum length: {pixel_count}")

        wavelength_buffer = (c_double * pixel_count)()
        self._reset_error()
        written = self._dll.seasdk_get_wavelengths(
            self.index,
            byref(self._error),
            wavelength_buffer,
            pixel_count,
        )
        self._raise_for_error("Reading wavelengths")
        if written != pixel_count:
            raise SeaSdkError(f"Expected {pixel_count} wavelengths, received {written}")

        self._pixel_count = pixel_count
        self._intensity_buffer = (c_double * pixel_count)()
        return np.ctypeslib.as_array(wavelength_buffer).copy()

    def set_integration_time(self, integration_time_us: int) -> None:
        self._reset_error()
        self._dll.seasdk_set_integration_time_microsec(
            self.index,
            byref(self._error),
            int(integration_time_us),
        )
        self._raise_for_error("Setting integration time")

    def read_spectrum(self) -> np.ndarray:
        self._reset_error()
        written = self._dll.seasdk_get_formatted_spectrum(
            self.index,
            byref(self._error),
            self._intensity_buffer,
            self._pixel_count,
        )
        self._raise_for_error("Reading spectrum")
        if written != self._pixel_count:
            raise SeaSdkError(
                f"Expected {self._pixel_count} intensities, received {written}"
            )
        return np.ctypeslib.as_array(self._intensity_buffer).copy()

    def close(self) -> None:
        if self._index is None:
            return
        index = self._index
        self._index = None
        self._reset_error()
        self._dll.seasdk_close_spectrometer(index, byref(self._error))

    def _try_open(self, index: int) -> bool:
        self._reset_error()
        return_code = self._dll.seasdk_open_spectrometer(index, byref(self._error))
        if return_code != 0 or self._error.value != 0:
            return False
        self._index = index
        return True

    def _read_text(self, function_name: str) -> str:
        buffer = create_string_buffer(64)
        self._reset_error()
        getattr(self._dll, function_name)(
            self.index,
            byref(self._error),
            buffer,
            len(buffer),
        )
        self._raise_for_error(function_name)
        return buffer.value.decode("ascii", errors="replace").strip()

    def _reset_error(self) -> None:
        self._error.value = 0

    def _raise_for_error(self, operation: str) -> None:
        if self._error.value:
            raise SeaSdkError(f"{operation} failed with error {self._error.value}")


def _device_worker(
    config: _WorkerConfig, command_queue: Any, response_queue: Any
) -> None:
    device: _SeaSdkDevice | None = None
    try:
        _pin_current_process(config.core_mask)
        device = _SeaSdkDevice(config.dll_path)
        model, serial_number = device.claim(
            set(config.excluded_serials),
            config.scan_limit,
            config.target_serial_number,
        )
        wavelengths = device.configure(config.integration_time_us)
        info = DeviceInfo(
            channel_index=config.channel_index,
            local_sdk_index=device.index,
            model=model,
            serial_number=serial_number,
            pixel_count=len(wavelengths),
            wavelengths=wavelengths,
            physical_core_index=config.channel_index,
            affinity_mask=config.core_mask,
            process_id=os.getpid(),
        )
        response_queue.put((_READY, info))

        while True:
            command, value = command_queue.get()
            if command == _CLOSE:
                return
            if command == _SET_INTEGRATION:
                device.set_integration_time(int(value))
                response_queue.put((_INTEGRATION_SET, None))
                continue
            if command != _READ:
                raise RuntimeError(f"Unknown worker command: {command!r}")

            started = perf_counter()
            values = device.read_spectrum()
            response_queue.put(
                (
                    _SPECTRUM,
                    Spectrum(
                        channel_index=config.channel_index,
                        values=values,
                        acquisition_seconds=perf_counter() - started,
                    ),
                )
            )
    except SpectrometerNotFoundError as exc:
        response_queue.put((_MISSING, str(exc)))
    except Exception as exc:
        response_queue.put((_ERROR, repr(exc)))
    finally:
        if device is not None:
            device.close()


class SignalGenerator:
    """Acquire spectra in parallel using one isolated process per device."""

    def __init__(
        self,
        int_time_1: int = 1000,
        int_time_2: int = 1000,
        device_count: int = DEVICE_COUNT,
        integration_times: Sequence[int] | None = None,
        serial_numbers: Sequence[str] | None = CHANNEL_SERIAL_NUMBERS,
        allow_missing: bool = False,
    ) -> None:
        self.device_count = self._validate_device_count(device_count)
        self.allow_missing = bool(allow_missing)
        self.int_time_1 = int(int_time_1)
        self.int_time_2 = int(int_time_2)
        self.integration_times = self._build_integration_times(integration_times)
        self.channel_serial_numbers = self._build_serial_numbers(serial_numbers)
        self._context = get_context("spawn")
        self._workers: list[_WorkerClient] = []
        self._closed = False
        self.last_acquisition_seconds = [0.0] * self.device_count

        try:
            self._start_workers()
        except Exception:
            self.close_spectrometers()
            raise

        self.devices = [worker.device for worker in self._workers]
        self.detected_device_count = len(self.devices)
        self.connected_channel_indices = [
            device.channel_index for device in self.devices
        ]
        self.missing_channel_indices = [
            channel_index
            for channel_index in range(self.device_count)
            if channel_index not in self.connected_channel_indices
        ]
        self._workers_by_channel = {
            worker.device.channel_index: worker for worker in self._workers
        }
        self.wavelengths = [device.wavelengths.copy() for device in self.devices]
        self.pixels = [device.pixel_count for device in self.devices]
        self.models = [device.model for device in self.devices]
        self.serial_numbers = [device.serial_number for device in self.devices]
        self._set_legacy_attributes()

    def __enter__(self) -> SignalGenerator:
        return self

    def __exit__(self, *_: object) -> None:
        self.close_spectrometers()

    def start_device_1(self) -> None:
        self.set_integration_time(0, self.int_time_1)

    def start_device_2(self) -> None:
        self.set_integration_time(1, self.int_time_2)

    def set_integration_time(self, device_index: int, integration_time_us: int) -> None:
        worker = self._worker(device_index)
        integration_time_us = int(integration_time_us)
        worker.command_queue.put((_SET_INTEGRATION, integration_time_us))
        self._receive(worker, _INTEGRATION_SET)
        self.integration_times[device_index] = integration_time_us

    def generate_x(self, device_index: int) -> np.ndarray:
        return self._worker(device_index).device.wavelengths.copy()

    def generate_all_x(self) -> list[np.ndarray]:
        return [worker.device.wavelengths.copy() for worker in self._workers]

    def generate_y(self, device_index: int) -> np.ndarray:
        worker = self._worker(device_index)
        worker.command_queue.put((_READ, None))
        spectrum = self._receive(worker, _SPECTRUM)
        self.last_acquisition_seconds[device_index] = spectrum.acquisition_seconds
        return spectrum.values

    def generate_all_y(self) -> list[np.ndarray]:
        for worker in self._workers:
            worker.command_queue.put((_READ, None))

        spectra = [self._receive(worker, _SPECTRUM) for worker in self._workers]
        for spectrum in spectra:
            self.last_acquisition_seconds[spectrum.channel_index] = (
                spectrum.acquisition_seconds
            )
        return [spectrum.values for spectrum in spectra]

    def generate_x1(self) -> np.ndarray:
        return self.generate_x(0)

    def generate_y1(self) -> np.ndarray:
        return self.generate_y(0)

    def generate_x2(self) -> np.ndarray:
        return self.generate_x(1)

    def generate_y2(self) -> np.ndarray:
        return self.generate_y(1)

    @property
    def core_assignments(self) -> list[dict[str, int | str]]:
        return [
            {
                "device": device.channel_number,
                "sdk_index": device.local_sdk_index,
                "model": device.model,
                "serial": device.serial_number,
                "physical_core": device.physical_core_index + 1,
                "affinity_mask": device.affinity_mask,
                "process_id": device.process_id,
            }
            for device in self.devices
        ]

    def close_spectrometers(self) -> None:
        """Stop every worker and release all spectrometers."""
        if self._closed:
            return
        self._closed = True

        for worker in self._workers:
            try:
                if worker.process.is_alive():
                    worker.command_queue.put((_CLOSE, None))
            except (OSError, ValueError):
                pass
        for worker in self._workers:
            worker.process.join(timeout=5)
            if worker.process.is_alive():
                worker.process.terminate()
                worker.process.join(timeout=2)
            worker.command_queue.close()
            worker.response_queue.close()

        self._workers.clear()

    def _start_workers(self) -> None:
        core_masks = get_physical_core_masks()
        if len(core_masks) < self.device_count:
            raise RuntimeError(
                f"Need {self.device_count} physical cores; found {len(core_masks)}"
            )

        claimed_serials: list[str] = []
        for channel_index in range(self.device_count):
            config = _WorkerConfig(
                channel_index=channel_index,
                core_mask=core_masks[channel_index],
                excluded_serials=tuple(claimed_serials),
                target_serial_number=self.channel_serial_numbers[channel_index],
                integration_time_us=self.integration_times[channel_index],
                scan_limit=self.device_count,
                dll_path=resource_path("SeaSDKx64.dll"),
            )
            try:
                worker = self._start_worker(config)
            except SpectrometerNotFoundError:
                if self.allow_missing:
                    continue
                raise
            self._workers.append(worker)
            if worker.device.serial_number in claimed_serials:
                raise SeaSdkError(
                    f"Duplicate spectrometer: {worker.device.serial_number}"
                )
            claimed_serials.append(worker.device.serial_number)

            target_serial = self.channel_serial_numbers[channel_index]
            if (
                target_serial is not None
                and worker.device.serial_number != target_serial
            ):
                raise SeaSdkError(
                    f"Channel {channel_index + 1} expected {target_serial}, "
                    f"received {worker.device.serial_number}"
                )

        if not self._workers:
            raise SpectrometerNotFoundError("No mapped spectrometers are connected")

    def _start_worker(self, config: _WorkerConfig) -> _WorkerClient:
        command_queue = self._context.Queue()
        response_queue = self._context.Queue()
        process = self._context.Process(
            target=_device_worker,
            args=(config, command_queue, response_queue),
            name=f"spectrometer-channel-{config.channel_index + 1}",
            daemon=True,
        )
        try:
            process.start()
            phase, payload = self._get_response(
                response_queue,
                config.channel_index,
                timeout=STARTUP_TIMEOUT_SECONDS,
            )
            if phase != _READY:
                if phase == _MISSING:
                    raise SpectrometerNotFoundError(
                        f"Channel {config.channel_index + 1}: {payload}"
                    )
                raise SeaSdkError(
                    f"Channel {config.channel_index + 1} failed to start: {payload}"
                )
            return _WorkerClient(process, command_queue, response_queue, payload)
        except Exception:
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)
            command_queue.close()
            response_queue.close()
            raise

    def _receive(self, worker: _WorkerClient, expected_phase: str) -> Any:
        timeout = max(
            RESPONSE_TIMEOUT_SECONDS,
            self.integration_times[worker.device.channel_index] / 1_000_000 + 5,
        )
        phase, payload = self._get_response(
            worker.response_queue,
            worker.device.channel_index,
            timeout,
        )
        if phase != expected_phase:
            raise SeaSdkError(
                f"Channel {worker.device.channel_number} expected "
                f"{expected_phase!r}, received {phase!r}: {payload}"
            )
        return payload

    @staticmethod
    def _get_response(
        response_queue: Any, channel_index: int, timeout: float
    ) -> tuple[str, Any]:
        try:
            phase, payload = response_queue.get(timeout=timeout)
        except Empty as exc:
            raise TimeoutError(
                f"Channel {channel_index + 1} did not respond within {timeout:.1f}s"
            ) from exc
        if phase == _ERROR:
            raise SeaSdkError(f"Channel {channel_index + 1}: {payload}")
        return phase, payload

    def _worker(self, device_index: int) -> _WorkerClient:
        if self._closed:
            raise RuntimeError("SignalGenerator is closed")
        if not 0 <= device_index < self.device_count:
            raise IndexError(f"Invalid device index: {device_index}")
        try:
            return self._workers_by_channel[device_index]
        except KeyError as exc:
            raise SpectrometerNotFoundError(
                f"Channel {device_index + 1} is not connected"
            ) from exc

    def _build_integration_times(
        self, integration_times: Sequence[int] | None
    ) -> list[int]:
        if integration_times is not None:
            if len(integration_times) != self.device_count:
                raise ValueError("Provide one integration time per device")
            return [int(value) for value in integration_times]

        values = [self.int_time_1] * self.device_count
        if self.device_count > 1:
            values[1] = self.int_time_2
        return values

    def _build_serial_numbers(
        self,
        serial_numbers: Sequence[str] | None,
    ) -> list[str | None]:
        if serial_numbers is None:
            return [None] * self.device_count
        if len(serial_numbers) < self.device_count:
            raise ValueError("Provide at least one serial number per device")

        values = [
            str(serial_number) for serial_number in serial_numbers[: self.device_count]
        ]
        if len(set(values)) != len(values):
            raise ValueError("Spectrometer serial numbers must be unique")
        return values

    def _set_legacy_attributes(self) -> None:
        devices_by_channel = {device.channel_index: device for device in self.devices}
        if device := devices_by_channel.get(0):
            self.pixel_1 = device.pixel_count
            self.wavelength_1 = device.wavelengths.tolist()
        if device := devices_by_channel.get(1):
            self.pixel_2 = device.pixel_count
            self.wavelength_2 = device.wavelengths.tolist()

    @staticmethod
    def _validate_device_count(device_count: int) -> int:
        device_count = int(device_count)
        if device_count <= 0:
            raise ValueError("device_count must be positive")
        return device_count


# Compatibility name used by the standalone benchmark.
ParallelSignalGenerator = SignalGenerator


def main() -> int:
    with SignalGenerator(integration_times=[40_000] * DEVICE_COUNT) as generator:
        for device in generator.devices:
            print(
                f"Channel {device.channel_number} ({device.serial_number}) -> "
                f"core {device.physical_core_index + 1}, process {device.process_id}"
            )

        started = perf_counter()
        spectra = generator.generate_all_y()
        elapsed = perf_counter() - started
        for channel_number, spectrum in enumerate(spectra, start=1):
            print(
                f"Channel {channel_number}: pixels={spectrum.size}, "
                f"min={spectrum.min():.2f}, max={spectrum.max():.2f}"
            )
        print(f"Eight-channel wall time: {elapsed * 1000:.2f} ms")
    return 0


if __name__ == "__main__":
    freeze_support()
    raise SystemExit(main())
