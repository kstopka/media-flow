from subprocess import SubprocessError

from .adb import list_phones
from .disks import list_disks


def available_device_ids() -> set[str]:
    available = set()
    try:
        available.update(disk.id for disk in list_disks() if disk.mounts)
    except (OSError, ValueError, SubprocessError):
        pass
    try:
        available.update(phone.id for phone in list_phones(ready_only=True))
    except (OSError, ValueError, SubprocessError):
        pass
    return available
