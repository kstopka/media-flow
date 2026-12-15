from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ImportFlow:
    id: str
    name: str
    source_device_id: str
    source_directory: str
    destination_device_id: str
    destination_directory: str
    ignored_extensions: tuple[str, ...] = ()
    start_date: datetime | None = None
