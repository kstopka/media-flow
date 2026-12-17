from dataclasses import dataclass


@dataclass(frozen=True)
class ArchiveLocation:
    device_id: str
    directory: str


@dataclass(frozen=True)
class ArchiveFlow:
    id: str
    name: str
    source: ArchiveLocation
    destinations: tuple[ArchiveLocation, ...]
