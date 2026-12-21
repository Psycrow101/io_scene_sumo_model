from dataclasses import dataclass
from typing import Any, List

from .context import Context
from .common import SlPlatform, SlRelocationType


@dataclass
class SlResourceRelocation:
    offset: int
    value: int


class SlResourceHeader:

    @staticmethod
    def skip(context: Context):
        num = 16 if context.is_x64 else 12
        context.cpu_reader.read_bytes(num)

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.id = cpu_reader.read_uint()
        if context.version >= SlPlatform.Android:
            self.ref_num = cpu_reader.read_uint()
            self.name_off = context.read_pointer()
        else:
            self.name_off, self.ref_num = cpu_reader.read_uint(2)

        return self

    def __init__(self):
        self.id: int = 0
        self.ref_num: int = 1
        self.name_off: int = 0


class SlResource:

    def read_relocations(self, context: Context):
        cpu_reader = context.cpu_reader

        relocations_num = cpu_reader.read_uint()

        for _ in range(relocations_num):
            offset, value = cpu_reader.read_int(2)

            if context.version <= 27:
                if value == -1:
                    value = SlRelocationType.Pointer
                elif value == -2:
                    value = SlRelocationType.GpuPointer
                else:
                    value = SlRelocationType.Resource | value >> 4

            self.relocations.append(SlResourceRelocation(offset, value))

    @classmethod
    def read(cls, context: Context, is_resource: bool):
        self = cls()

        cpu_reader = context.cpu_reader

        cpu_data_pos = cpu_reader.get_pos()

        if is_resource:
            header = SlResourceHeader.read(context)
            self.id = header.id

            # TODO: SlResourceCollision
            name_off = header.name_off
            if name_off == 0:
                cpu_reader.set_pos(cpu_data_pos + 32)
                name_off = 48 + cpu_reader.read_uint() * 20

        else:
            cpu_reader.read_bytes(20)
            self.id = cpu_reader.read_uint()

            if context.version >= SlPlatform.Android:
                cpu_reader.read_bytes(8)
            else:
                cpu_reader.read_bytes(4)

            name_off = cpu_reader.read_uint()

        cpu_reader.set_pos(cpu_data_pos + name_off)
        self.name = cpu_reader.read_string()
        self.is_resource = is_resource

        return self

    def __init__(self):
        self.id: int = 0
        self.type: int = 0
        self.name: str = ""
        self.is_resource: bool = False
        self.asset: Any = None
        self.relocations: List[SlResourceRelocation] = []
