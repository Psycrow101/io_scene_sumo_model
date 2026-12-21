from typing import Tuple

from .context import Context


class SlCullSphere:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.sphere_center = cpu_reader.read_float(3)
        self.radius = cpu_reader.read_float()
        self.box_center = cpu_reader.read_float(4)
        self.extents = cpu_reader.read_float(4)

        return self

    def __init__(self):
        self.sphere_center: Tuple[float]
        self.radius: float
        self.box_center: Tuple[float]
        self.extents: Tuple[float]
