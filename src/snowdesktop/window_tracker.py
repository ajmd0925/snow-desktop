"""Platform-independent, physical-pixel window geometry."""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class WindowInfo:
    id: str
    x: float
    y: float
    width: float
    height: float
    title: str = ""
    app: str = ""
    panel: bool = False
    # Insets from the decorated frame to the client, in physical pixels in
    # trackers and logical pixels after Overlay.local_windows(). L, T, R, B.
    frame_extents: tuple[float, float, float, float] | None = None

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height

    def contains(self, x, y):
        return self.x <= x < self.right and self.y <= y < self.bottom

    @property
    def client_rect(self):
        """Content rectangle; keep a 32px title band when geometry is unknown."""
        if self.panel:
            return self.x, self.y, self.width, self.height
        left, top, right, bottom = self.frame_extents or (0, min(32, self.height), 0, 0)
        return (self.x+left, self.y+top, max(0, self.width-left-right),
                max(0, self.height-top-bottom))


class WindowTracker(ABC):
    """Return windows in bottom-to-top stacking order. Exclude our own HWNDs/XIDs."""
    def __init__(self):
        self.excluded = set()
        self.error = ""

    @abstractmethod
    def poll(self) -> list[WindowInfo]:
        raise NotImplementedError

    def close(self):
        pass
