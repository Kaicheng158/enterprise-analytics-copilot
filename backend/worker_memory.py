"""Memory samples for our own disposable workers only. Missing values never mean zero."""
from functools import lru_cache
import subprocess
import sys


@lru_cache(maxsize=1)
def _darwin_sampler():
    import ctypes

    # macOS SDK: sys/resource.h rusage_info_v0 and libproc.h proc_pid_rusage.
    # V0 is a fixed, versioned structure. Both memory fields are in bytes.
    class Usage(ctypes.Structure):
        _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
            (field, ctypes.c_uint64) for field in (
                "user_time", "system_time", "idle_wakeups", "interrupt_wakeups", "pageins",
                "wired_size", "resident_size", "phys_footprint", "start_time", "exit_time"
            )
        ]

    read = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage
    read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(Usage)]
    read.restype = ctypes.c_int

    def sample(pid):
        usage = Usage()
        if read(pid, 0, ctypes.byref(usage)) != 0 or not usage.resident_size:
            return None
        return (max(usage.resident_size, usage.phys_footprint) + 1023) // 1024

    return sample


def worker_sample(child, timeout):
    """Get RSS in KiB from a server-created Popen or multiprocessing.Process."""
    try:
        result = subprocess.run(["/bin/ps", "-o", "rss=", "-p", str(child.pid)],
                                timeout=timeout, capture_output=True, check=False)
        return result.stdout if result.returncode == 0 else None
    except PermissionError:
        # Some macOS hosts prohibit launching ps. Only ask for the child we
        # already supervise. No enumeration, alternate identity, or elevation.
        if sys.platform != "darwin":
            raise
        try:
            return _darwin_sampler()(child.pid)
        except (AttributeError, ImportError, OSError):
            return None


def preview_sample(child):
    """Sample the supervised reader without spawning ps on each macOS timer tick."""
    if sys.platform == "darwin":
        try:
            measured = _darwin_sampler()(child.pid)
        except (OSError, AttributeError, ImportError):
            measured = None
        if measured is not None:
            return measured
    return worker_sample(child, 2)
