from __future__ import annotations

from time import perf_counter

import numpy as np

from spectrometer import DEVICE_COUNT, ParallelSignalGenerator


INTEGRATION_US = 40_000
WARMUP_CYCLES = 3
MEASURED_CYCLES = 50


def main() -> int:
    generator = ParallelSignalGenerator(
        integration_times=[INTEGRATION_US] * DEVICE_COUNT
    )
    try:
        for _ in range(WARMUP_CYCLES):
            generator.generate_all_y()

        cycle_times = []
        for cycle in range(MEASURED_CYCLES):
            started = perf_counter()
            spectra = generator.generate_all_y()
            cycle_times.append(perf_counter() - started)
            for channel, spectrum in enumerate(spectra, start=1):
                if spectrum.size != 4096 or not np.all(np.isfinite(spectrum)):
                    raise RuntimeError(
                        f"Invalid spectrum on channel {channel}, cycle {cycle + 1}"
                    )

        milliseconds = np.asarray(cycle_times) * 1000
        mean_seconds = float(np.mean(cycle_times))
        print(f"Integration time: {INTEGRATION_US / 1000:.1f} ms")
        print(f"Measured cycles: {MEASURED_CYCLES}")
        print(
            f"Eight-channel cycle: mean={np.mean(milliseconds):.2f} ms, "
            f"p95={np.percentile(milliseconds, 95):.2f} ms, "
            f"min={np.min(milliseconds):.2f} ms, "
            f"max={np.max(milliseconds):.2f} ms"
        )
        print(f"Per-channel rate: {1.0 / mean_seconds:.2f} samples/second")
        print(
            f"Aggregate rate: {DEVICE_COUNT / mean_seconds:.2f} spectra/second"
        )
        print("OVERALL: PASS")
        return 0
    finally:
        generator.close_spectrometers()


if __name__ == "__main__":
    raise SystemExit(main())
