from typing import List

from .common import SlPlatform
from .context import Context
from .sl_resource import SlResourceHeader


class SlSampler:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.resource_header = SlResourceHeader.read(context)

        prev_pos = cpu_reader.get_pos()
        self.name = context.load_string(self.resource_header.name_off)
        cpu_reader.set_pos(prev_pos)

        self.texture_resource_id = context.read_pointer()
        self.index = cpu_reader.read_uint()
        self.flags = cpu_reader.read_uint()
        self.mipmap_lod_bias = cpu_reader.read_uint()
        self_off = context.read_pointer()

        if context.is_x64:
            cpu_reader.read_bytes(20)
        else:
            cpu_reader.read_bytes(8)

        return self

    def __init__(self):
        self.resource_header: SlResourceHeader = None
        self.name = ""
        self.texture_resource_id = 0
        self.index = 0
        self.flags = 0
        self.mipmap_lod_bias = 0


class SlConstantBuffer:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.resource_header = SlResourceHeader.read(context)

        prev_pos = cpu_reader.get_pos()
        self.name = context.load_string(self.resource_header.name_off)
        cpu_reader.set_pos(prev_pos)

        if context.version <= 27:
            self.flags = cpu_reader.read_uint()
            context.read_pointer()
            self.index = cpu_reader.read_uint()

            size = cpu_reader.read_uint()
            assert size == cpu_reader.read_uint(), "Unsupported size parameter in legacy constant buffer!"

            context.read_pointer() # 0

            cbs_off, cbc_use_gpu = context.read_stream_pointer()
            if cbs_off != 0 or cbc_use_gpu:
                prev_pos = cpu_reader.get_pos()
                self.data = context.load_stream(cbs_off, size, cbc_use_gpu)
                cpu_reader.set_pos(prev_pos)

            context.read_pointer() # 0x24 - Platform pointer

            return self

        self.cb_desc_resource_id = context.read_pointer()
        self.cb_desc_index = context.read_pointer()

        if context.version >= SlPlatform.Android:
            cbs_off, cbc_use_gpu = context.read_stream_pointer()
            self.index = cpu_reader.read_uint()
            size = cpu_reader.read_uint()
            context.read_pointer()

        else:
            self.index = cpu_reader.read_uint()
            size = cpu_reader.read_uint()
            context.read_pointer()
            cbs_off, cbc_use_gpu = context.read_stream_pointer()

        context.read_pointer() # 0x24 - Platform pointer
        self.flags = cpu_reader.read_uint()

        if cbs_off != 0 or cbc_use_gpu:
            prev_pos = cpu_reader.get_pos()
            self.data = context.load_stream(cbs_off, size, cbc_use_gpu)
            cpu_reader.set_pos(prev_pos)
            # TODO: big endian

        if context.is_x64:
            cpu_reader.read_bytes(12)
        else:
            cpu_reader.read_bytes(4)

        return self

    def __init__(self):
        self.resource_header: SlResourceHeader = None
        self.name = ""
        self.index = 0
        self.flags = 0
        self.data = b""
        self.cb_desc_resource_id = 0
        self.cb_desc_index = 0


class SlMaterial2:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        SlResourceHeader.skip(context)

        max_samplaers = 16 if context.version >= SlPlatform.Win64 else 8
        max_constant_buffers = 14 if context.version >= SlPlatform.Win64 else 8

        self.shader_resource_id = context.read_pointer()
        context.read_pointer() # SlMaterialBinding

        if context.version >= SlPlatform.Android:
            buffer_off = context.read_pointer()
            buffer_offset_off = context.read_pointer()

            sample_off = context.read_pointer()

            for _ in range(max_samplaers):
                sampler = context.read_object(SlSampler)
                self.samplers.append(sampler)

            cbs_off = context.read_pointer()

            for _ in range(max_constant_buffers):
                constant_buffer = context.read_object(SlConstantBuffer)
                self.cbs.append(constant_buffer)

            buffers_num = cpu_reader.read_uint()
            self.samplers_num = cpu_reader.read_uint()
            self.flags = cpu_reader.read_uint()
            self.cbs_num = cpu_reader.read_uint()

        else:
            buffers_num = cpu_reader.read_uint()
            buffer_off = context.read_pointer()
            buffer_offset_off = context.read_pointer()

            self.samplers_num = cpu_reader.read_uint()
            samples_off = context.read_pointer()

            self.flags = cpu_reader.read_uint()

            for _ in range(max_samplaers):
                sampler = context.read_object(SlSampler)
                self.samplers.append(sampler)

            self.cbs_num = cpu_reader.read_uint()
            cbs_off = context.read_pointer()

            for _ in range(max_constant_buffers):
                constant_buffer = context.read_object(SlConstantBuffer)
                self.cbs.append(constant_buffer)

        context.read_pointer() # Platform pointer

        for i in range(buffers_num):
            self._shader_program_datas.append(context.load_stream(buffer_off + (i * 48), 48, False))

        cpu_reader.set_pos(context._cpu_base_pos + buffer_offset_off)
        for i in range(buffers_num - 1):
            self._shader_program_offsets.append(context.read_pointer() - buffer_off)

        return self

    def __init__(self):
        self.shader_resource_id: int = 0
        self.flags = 0
        self.samplers_num = 0
        self.cbs_num = 0
        self.samplers: List[SlSampler] = []
        self.cbs: List[SlConstantBuffer] = []
        self._shader_program_datas: List[bytes] = []
        self._shader_program_offsets: List[int] = []
