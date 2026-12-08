"""Run the whole suite in ONE process with a stall watchdog and per-test timings.

    python tests/run_all.py            (Windows: py tests\\run_all.py)

Same tests as `python -m unittest discover -s tests -v`. Extra: if any single test runs longer than
STALL_S seconds, the stack of every thread is written to tests/stall_traceback.txt (and stderr) so
a hang shows exactly where it is; the run is not killed. At the end it prints the counts, the total
time and the ten slowest tests. Exit code 0 only if nothing failed or errored.
"""
import faulthandler
import os
import sys
import time
import unittest

STALL_S = int(os.environ.get("SPORTSENGINE_STALL_S", "300"))
HERE = os.path.dirname(os.path.abspath(__file__))


class TimedResult(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.times = []
        self._log = open(os.path.join(HERE, "stall_traceback.txt"), "w")

    def startTest(self, test):
        self._t0 = time.perf_counter()
        self._log.seek(0)
        self._log.truncate()
        self._log.write(f"test running when the watchdog fired: {test.id()}\n")
        self._log.flush()
        faulthandler.dump_traceback_later(STALL_S, repeat=True, file=self._log)
        super().startTest(test)

    def stopTest(self, test):
        faulthandler.cancel_dump_traceback_later()
        self.times.append((time.perf_counter() - self._t0, test.id()))
        super().stopTest(test)

    def close(self):
        faulthandler.cancel_dump_traceback_later()
        self._log.close()


def main():
    sys.path.insert(0, os.path.dirname(HERE))
    suite = unittest.defaultTestLoader.discover(HERE, top_level_dir=HERE)
    runner = unittest.TextTestRunner(verbosity=2, resultclass=TimedResult)
    t0 = time.perf_counter()
    res = runner.run(suite)
    res.close()
    total = time.perf_counter() - t0
    n = res.testsRun
    bad = len(res.failures) + len(res.errors) + len(res.unexpectedSuccesses)
    print(f"\nSUMMARY ran={n} passed={n - bad - len(res.skipped) - len(res.expectedFailures)} "
          f"failed={len(res.failures)} errors={len(res.errors)} skipped={len(res.skipped)} time={total:.1f}s")
    for reason in sorted({r for _, r in res.skipped}):
        print("  skipped because:", reason)
    print("slowest tests:")
    for d, i in sorted(res.times, reverse=True)[:10]:
        print(f"  {d:7.2f}s  {i}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
