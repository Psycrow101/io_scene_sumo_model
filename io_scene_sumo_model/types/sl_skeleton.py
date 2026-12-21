from typing import List, Tuple

from .sl_resource import SlResourceHeader
from .context import Context


class SlSkeleton:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        cpu_data_pos = cpu_reader.get_pos()

        SlResourceHeader.skip(context)

        pose_off, joint_names_off, joint_hashes_off, \
        entity_names_off, attribute_names_off = context.read_pointer(5)

        is_legacy_skeleton = context.version <= 19

        if not is_legacy_skeleton:
            bind_pose_matrices_off, attribute_uservals_off = context.read_pointer(2)

        # read pose
        cpu_reader.set_pos(cpu_data_pos + pose_off)
        magic = cpu_reader.read_uint() # SKEL
        cpu_reader.read_uint() # data size
        joints_num, attributes_num = cpu_reader.read_ushort(2)
        cpu_reader.read_uint(2) # joints_num and attributes_num again

        joints_parents_lookup_pos = cpu_reader.get_pos() + cpu_reader.read_uint()
        joint_trees_pos = cpu_reader.get_pos() + cpu_reader.read_uint()
        joint_transforms_pos = cpu_reader.get_pos() + cpu_reader.read_uint()
        attribute_values_pos = cpu_reader.get_pos() + cpu_reader.read_uint()

        if is_legacy_skeleton:
            attribute_uservals_off = attribute_values_pos - cpu_data_pos

        # read joint names
        cpu_reader.set_pos(cpu_data_pos + joint_names_off)
        joint_names_ptrs = [context.read_pointer() for _ in range(joints_num)]
        for ptr in joint_names_ptrs:
            cpu_reader.set_pos(cpu_data_pos + ptr)
            self.joint_names.append(cpu_reader.read_string())

        # read entity names
        cpu_reader.set_pos(cpu_data_pos + entity_names_off)
        entity_names_ptrs = [context.read_pointer() for _ in range(attributes_num)]
        for ptr in entity_names_ptrs:
            cpu_reader.set_pos(cpu_data_pos + ptr)
            self.entity_names.append(cpu_reader.read_string())

        # read attribute names
        cpu_reader.set_pos(cpu_data_pos + attribute_names_off)
        attribute_names_ptrs = [context.read_pointer() for _ in range(attributes_num)]
        for ptr in attribute_names_ptrs:
            cpu_reader.set_pos(cpu_data_pos + ptr)
            self.attribute_names.append(cpu_reader.read_string())

        # TODO: set SlAttribute

        # read joint matrices
        cpu_reader.set_pos(cpu_data_pos + bind_pose_matrices_off)
        self.joint_matrices = [cpu_reader.read_float(16) for _ in range(joints_num)]

        # read joint parents
        cpu_reader.set_pos(joints_parents_lookup_pos)
        self.joint_parents = [cpu_reader.read_short() for _ in range(joints_num)]

        # TODO: other data

        return self

    def __init__(self):
        self.joint_names: List[str] = []
        self.joint_matrices: List[Tuple[float]] = []
        self.joint_parents: List[int] = []
        self.entity_names: List[str] = []
        self.attribute_names: List[str] = []
