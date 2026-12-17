from dataclasses import dataclass
from enum import Enum


class SortMethod(str, Enum):
    MEDIA_BY_MONTH = "photos_by_month"  # Wartość używana w zapisanych sortowaniach.
    GOPRO_BY_DAY = "gopro_by_day"


@dataclass(frozen=True)
class SortFlow:
    id: str
    name: str
    staging_device_id: str
    staging_directory: str
    destination_directory: str
    method: SortMethod = SortMethod.MEDIA_BY_MONTH
