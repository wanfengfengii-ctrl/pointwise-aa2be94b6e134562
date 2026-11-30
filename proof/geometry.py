from dataclasses import dataclass


@dataclass(frozen=True)
class PaperBounds:
    width: int
    height: int


@dataclass(frozen=True)
class MillimetreRect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def area(self):
        return max(0, self.right - self.left) * max(0, self.bottom - self.top)

    def corners(self):
        return (
            (self.left, self.top), (self.left, self.bottom),
            (self.right, self.top), (self.right, self.bottom),
        )


@dataclass(frozen=True)
class CutLine:
    axis: str
    position: int


def signed_side(line, x, y):
    return (x if line.axis == 'x' else y) - line.position


def is_within_paper(rect, paper):
    return all(0 <= x <= paper.width and 0 <= y <= paper.height for x, y in rect.corners())
