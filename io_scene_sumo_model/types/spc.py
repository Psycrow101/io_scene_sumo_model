from typing import List

from .common import SlPlatform, SlResourceType
from .sl_resource import SlResource
from .sl_anim import SlAnim
from .sl_material import SlMaterial2
from .sl_model import SlModel
from .sl_skeleton import SlSkeleton
from .sl_texture import SlTexture

from .context import Context
from .io.reader import Reader


asset_class_map = {
    SlResourceType.SlAnim: SlAnim,
    SlResourceType.SlMaterial2: SlMaterial2,
    SlResourceType.SlModel: SlModel,
    SlResourceType.SlSkeleton: SlSkeleton,
    SlResourceType.SlTexture: SlTexture,
}


class SPC:

    def read_resource(self, context: Context) -> SlResource:
        RelocationChunkType = 0x0eb411b1

        resource_type, version, next_cpu_off, cpu_data_len, \
        next_gpu_off, gpu_data_len, unk, node_type = context.cpu_reader.read_uint(8)

        if version <= 27:
            if resource_type == SlResourceType.SlOldSkeleton:
                resource_type = SlResourceType.SlSkeleton
            else:
                resource_type = resource_type >> 4

        if version > 11:
            is_resource = node_type != 0
        else:
            # TODO:
            is_resource = 0

        cpu_data_pos = context.cpu_reader.get_pos()
        gpu_data_pos = context.gpu_reader.get_pos()

        context.set_version(version, version == SlPlatform.Win64)

        resource = SlResource.read(context, is_resource)
        resource.type = resource_type

        # read relocation chunk
        context.cpu_reader.set_pos(cpu_data_pos - 32 + next_cpu_off)

        rel_type = context.cpu_reader.read_uint()
        if version <= 27:
            rel_type = rel_type >> 4

        assert rel_type == RelocationChunkType, "Expected relocation chunk (%d)" % rel_type

        context.cpu_reader.read_bytes(4)
        next_cpu_off = context.cpu_reader.read_uint()
        context.cpu_reader.read_bytes(20)

        rel_data_pos = context.cpu_reader.get_pos()

        resource.read_relocations(context)

        # read resource asset
        if is_resource:
            asset_class = asset_class_map.get(resource_type)
            if asset_class:
                context.set_base_pos(cpu_data_pos, gpu_data_pos)
                context.set_relocations({rel.offset: rel.value for rel in resource.relocations})
                resource.asset = context.load_object(asset_class, 0)

        context.cpu_reader.set_pos(rel_data_pos - 32 + next_cpu_off)
        context.gpu_reader.set_pos(gpu_data_pos + next_gpu_off)

        return resource

    def load_memory(self, cpu_data: bytes, gpu_data: bytes):
        cpu_reader = Reader(cpu_data)
        gpu_reader = Reader(gpu_data)
        context = Context(cpu_reader, gpu_reader)

        while cpu_reader.buffered() > 0:
            resource = self.read_resource(context)
            self.resources.append(resource)

    def load_file(self, filename: str):
        if ".cpu" in filename:
            cpu_filename = filename
            gpu_filename = filename.replace(".cpu", ".gpu")
        else:
            cpu_filename = filename.replace(".gpu", ".cpu")
            gpu_filename = filename

        with open(cpu_filename, mode="rb") as cpu_file, open(gpu_filename, mode="rb") as gpu_file:
            cpu_data = cpu_file.read()
            gpu_data = gpu_file.read()
            self.load_memory(cpu_data, gpu_data)

    def clear(self):
        self.resources: List[SlResource] = []

    def __init__(self):
        self.clear()
