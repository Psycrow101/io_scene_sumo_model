from typing import Dict, Tuple, Union

from .common import SlRelocationType, SlPlatform
from .io.reader import Reader


class Context:

    def set_version(self, version: int, is_x64: bool):
        self.version = version
        self.is_x64 = is_x64

    def set_base_pos(self, cpu_base_pos: int, gpu_base_pos: int):
        self._cpu_base_pos = cpu_base_pos
        self._gpu_base_pos = gpu_base_pos

    def set_relocations(self, relocations: Dict[int, int]):
        self._relocation = relocations

    def load_object(self, rescls, off: int):
        self.cpu_reader.set_pos(self._cpu_base_pos + off)
        return rescls.read(self)

    def load_stream(self, off: int, size: int, use_gpu:bool) -> bytes:
        if use_gpu:
            self.gpu_reader.set_pos(self._gpu_base_pos + off)
            return self.gpu_reader.read_bytes(size)

        self.cpu_reader.set_pos(self._cpu_base_pos + off)
        return self.cpu_reader.read_bytes(size)

    def load_string(self, off: int):
        self.cpu_reader.set_pos(self._cpu_base_pos + off)
        return self.cpu_reader.read_string()

    def load_objects_list(self, rescls, off: int, num: int):
        if off == 0 or num == 0:
            return []

        prev_pos = self.cpu_reader.get_pos()
        self.cpu_reader.set_pos(self._cpu_base_pos + off)
        objs = [rescls.read(self) for _ in range(num)]
        self.cpu_reader.set_pos(prev_pos)
        return objs

    def read_pointer(self, num=1) -> Union[int, Tuple[int]]:
        if self.is_x64:
            return self.cpu_reader.read_quad(num)
        return self.cpu_reader.read_uint(num)

    def read_object(self, rescls):
        object_off = self.read_pointer()
        if object_off == 0:
            return None

        prev_pos = self.cpu_reader.get_pos()
        obj = self.load_object(rescls, object_off)
        self.cpu_reader.set_pos(prev_pos)
        return obj

    def read_stream_pointer(self) -> Tuple[int, bool]:
        reloaction_offset = self.cpu_reader.get_pos() - self._cpu_base_pos
        off = self.read_pointer()

        relocation_type = self._relocation.get(reloaction_offset)
        return off, relocation_type == SlRelocationType.GpuPointer

    def read_stream(self, size: int) -> Tuple[bytes, bool]:
        off, use_gpu = self.read_stream_pointer()

        if size == 0:
            return b"", False

        prev_pos = self.cpu_reader.get_pos()
        res = self.load_stream(off, size, use_gpu)
        self.cpu_reader.set_pos(prev_pos)
        return res, use_gpu

    def __init__(self, cpu_reader: Reader, gpu_reader: Reader):
        self.cpu_reader = cpu_reader
        self.gpu_reader = gpu_reader
        self.version = SlPlatform.Win32
        self.is_x64 = False
        self._cpu_base_pos = 0
        self._gpu_base_pos = 0
        self._relocation: Dict[int, int] = {}
