from enum import IntEnum

from .common import SlPlatform
from .context import Context
from .sl_resource import SlResourceHeader


class SlTextureType(IntEnum):
    Not              = 0
    Argb32           = 1
    L8               = 2
    G16R16           = 3
    Bc1              = 4
    Bc2              = 5
    Bc3              = 6
    R16F             = 11
    G16FR16F         = 12
    A16FB16FG16FR16F = 13
    R32F             = 15
    G32FR32F         = 16
    A32FB32FG32FR32F = 17
    ATI2XY           = 31


class SlTexture:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        SlResourceHeader.skip(context)

        self.width, self.height = cpu_reader.read_uint(2)
        cpu_reader.read_uint() # 0
        self.format = cpu_reader.read_uint()
        self.mips = cpu_reader.read_uint()
        self.cubemap = cpu_reader.read_uint()
        context.read_pointer()

        if context.version == SlPlatform.Win64:
            cpu_reader.read_bytes(16)
            data_off, data_use_gpu = context.read_stream_pointer()
            cpu_reader.read_bytes(16)
            data_size = cpu_reader.read_uint()
            self.data = context.load_stream(data_off, data_size, data_use_gpu)

        else:
            cpu_reader.read_bytes(20)
            data_size = cpu_reader.read_uint()
            self.data, _ = context.read_stream(data_size)

        return self

    def __init__(self):
        self.width = 0
        self.height = 0
        self.format = SlTextureType.Bc3
        self.mips = 0
        self.cubemap = 0
        self.data = b""
