from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    details: str
    display_name: str | None = None
    mounts: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return self.display_name or self.name
