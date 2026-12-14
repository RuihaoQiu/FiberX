from __future__ import annotations

from ctypes import (
    POINTER,
    byref,
    c_char,
    c_double,
    c_int,
    c_size_t,
    c_ulong,
    c_void_p,
    cdll,
    create_string_buffer,
)
from multiprocessing import get_context
from pathlib import Path
from queue import Empty
from time import perf_counter
import ctypes
import os

from spectrometer import CHANNEL_SERIAL_NUMBERS, physical_core_masks


DEVICE_COUNT = 8
INTEGRATION_US = 40_000
COMMAND_TIMEOUT_SECONDS = 20
DLL_PATH = Path(__file__).with_name("SeaSDKx64.dll")


def configure_dll(dll) -> None:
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


def pin_process(core_mask: int) -> None:
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = c_void_p
    kernel32.SetProcessAffinityMask.argtypes = [c_void_p, c_size_t]
    kernel32.SetProcessAffinityMask.restype = c_int
    if not kernel32.SetProcessAffinityMask(
        kernel32.GetCurrentProcess(), c_size_t(core_mask)
    ):
        raise ctypes.WinError()


def read_text(dll, function_name: str, index: int, error: c_int) -> str:
    buffer = create_string_buffer(64)
    error.value = 0
    getattr(dll, function_name)(index, byref(error), buffer, len(buffer))
    if error.value != 0:
        raise RuntimeError(f"{function_name} failed with error {error.value}")
    return buffer.value.decode("ascii", errors="replace").strip()


def device_worker(
    worker_number: int,
    core_mask: int,
    excluded_serials: tuple[str, ...],
    target_serial: str,
    command_queue,
    result_queue,
) -> None:
    dll = None
    opened_index = None
    error = c_int(0)
    try:
        pin_process(core_mask)
        dll = cdll.LoadLibrary(str(DLL_PATH))
        configure_dll(dll)

        serial = ""
        model = ""
        for candidate_index in range(DEVICE_COUNT):
            error.value = 0
            return_code = dll.seasdk_open_spectrometer(candidate_index, byref(error))
            if return_code != 0 or error.value != 0:
                continue

            candidate_serial = read_text(
                dll, "seasdk_get_serial_number", candidate_index, error
            )
            if (
                candidate_serial in excluded_serials
                or candidate_serial != target_serial
            ):
                error.value = 0
                dll.seasdk_close_spectrometer(candidate_index, byref(error))
                continue

            opened_index = candidate_index
            serial = candidate_serial
            model = read_text(dll, "seasdk_get_model", candidate_index, error)
            break

        if opened_index is None:
            result_queue.put(
                {
                    "phase": "ready",
                    "ok": False,
                    "worker": worker_number,
                    "error": "no unowned spectrometer could be opened",
                }
            )
            return

        error.value = 0
        dll.seasdk_set_integration_time_microsec(
            opened_index, byref(error), INTEGRATION_US
        )
        if error.value != 0:
            raise RuntimeError(f"set integration failed with error {error.value}")

        error.value = 0
        pixels = dll.seasdk_get_formatted_spectrum_length(opened_index, byref(error))
        if error.value != 0 or pixels <= 0:
            raise RuntimeError(f"spectrum length={pixels}, error={error.value}")
        wavelengths = (c_double * pixels)()
        error.value = 0
        written = dll.seasdk_get_wavelengths(
            opened_index, byref(error), wavelengths, pixels
        )
        if error.value != 0 or written != pixels:
            raise RuntimeError(f"wavelengths={written}/{pixels}, error={error.value}")

        result_queue.put(
            {
                "phase": "ready",
                "ok": True,
                "worker": worker_number,
                "pid": os.getpid(),
                "core_mask": core_mask,
                "local_index": opened_index,
                "serial": serial,
                "model": model,
                "pixels": pixels,
                "wavelength": (wavelengths[0], wavelengths[pixels - 1]),
            }
        )

        while True:
            command = command_queue.get(timeout=COMMAND_TIMEOUT_SECONDS)
            if command == "close":
                return
            if command != "read":
                raise RuntimeError(f"unknown command {command!r}")

            intensity = (c_double * pixels)()
            error.value = 0
            started = perf_counter()
            written = dll.seasdk_get_formatted_spectrum(
                opened_index, byref(error), intensity, pixels
            )
            elapsed = perf_counter() - started
            if error.value != 0 or written != pixels:
                raise RuntimeError(f"spectrum={written}/{pixels}, error={error.value}")
            result_queue.put(
                {
                    "phase": "spectrum",
                    "ok": True,
                    "worker": worker_number,
                    "serial": serial,
                    "elapsed": elapsed,
                    "minimum": min(intensity),
                    "maximum": max(intensity),
                }
            )
    except BaseException as exc:
        result_queue.put(
            {
                "phase": "error",
                "ok": False,
                "worker": worker_number,
                "error": repr(exc),
            }
        )
    finally:
        if dll is not None and opened_index is not None:
            error.value = 0
            dll.seasdk_close_spectrometer(opened_index, byref(error))


def main() -> int:
    context = get_context("spawn")
    core_masks = physical_core_masks()
    if len(core_masks) < DEVICE_COUNT:
        raise RuntimeError(
            f"Need {DEVICE_COUNT} physical cores, found {len(core_masks)}"
        )

    processes = []
    command_queues = []
    result_queues = []
    claimed_serials: list[str] = []
    ready_messages = []

    try:
        for worker_number in range(DEVICE_COUNT):
            command_queue = context.Queue()
            result_queue = context.Queue()
            process = context.Process(
                target=device_worker,
                args=(
                    worker_number,
                    core_masks[worker_number],
                    tuple(claimed_serials),
                    CHANNEL_SERIAL_NUMBERS[worker_number],
                    command_queue,
                    result_queue,
                ),
                name=f"spectrometer-core-{worker_number + 1}",
            )
            process.start()
            processes.append(process)
            command_queues.append(command_queue)
            result_queues.append(result_queue)

            try:
                message = result_queue.get(timeout=COMMAND_TIMEOUT_SECONDS)
            except Empty:
                print(f"Worker {worker_number + 1} timed out during startup")
                return 1
            ready_messages.append(message)
            print(f"READY {message}")
            if not message.get("ok"):
                return 1
            if message["serial"] in claimed_serials:
                print(f"Duplicate device claimed: {message['serial']}")
                return 1
            if message["serial"] != CHANNEL_SERIAL_NUMBERS[worker_number]:
                print(
                    f"Channel {worker_number + 1} expected "
                    f"{CHANNEL_SERIAL_NUMBERS[worker_number]}, "
                    f"received {message['serial']}"
                )
                return 1
            claimed_serials.append(message["serial"])

        started = perf_counter()
        for command_queue in command_queues:
            command_queue.put("read")
        spectra = [
            result_queue.get(timeout=COMMAND_TIMEOUT_SECONDS)
            for result_queue in result_queues
        ]
        parallel_elapsed = perf_counter() - started

        for message in spectra:
            print(f"SPECTRUM {message}")
        passed = all(message.get("ok") for message in spectra)
        print(f"Parallel wall time: {parallel_elapsed * 1000:.2f} ms")
        print(
            f"Aggregate rate: " f"{DEVICE_COUNT / parallel_elapsed:.2f} spectra/second"
        )
        print("OVERALL: PASS" if passed else "OVERALL: FAIL")
        return 0 if passed else 1
    finally:
        for command_queue in command_queues:
            try:
                command_queue.put("close")
            except BaseException:
                pass
        for process in processes:
            process.join(timeout=5)
            if process.is_alive():
                process.terminate()
                process.join(timeout=2)


if __name__ == "__main__":
    raise SystemExit(main())
