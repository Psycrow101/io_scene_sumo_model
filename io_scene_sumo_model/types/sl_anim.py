from typing import List

from .sl_resource import SlResourceHeader
from .context import Context


class SlAnimBlendLeaf:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.frames_off, self.frames_num = cpu_reader.read_ushort(2)
        self.offsets = [cpu_reader.read_ushort() - 40 for _ in range(14)]

        return self

    def __init__(self):
        self.frames_off: int = 0
        self.frames_num: int = 0
        self.offsets: List[int] = []
        self.data: bytes = b""


class SlAnimBlendBranch:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.frames_off, self.frames_num, self.flags = cpu_reader.read_uint(3)

        return self

    def __init__(self):
        self.frames_off: int = 0
        self.frames_num: int = 0
        self.flags: int = 0
        self.leaf: SlAnimBlendLeaf = None


class SlAnim:

    @staticmethod
    def calculate_stream_size(commands: List[int], num_components: int) -> int:
        bits = 0
        for cmd in commands:
            cmd &= 0xFFFFFFFF
            for _ in range(num_components):
                part1 = cmd >> 31
                part2 = ((cmd << 1) & 0xFFFFFFFF) >> 28
                part3 = ((cmd << 5) & 0xFFFFFFFF) >> 27
                bits += part1 + part2 + part3
                cmd = (cmd << 10) & 0xFFFFFFFF

        return (bits + 7) // 8

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        cpu_data_pos = cpu_reader.get_pos()

        SlResourceHeader.skip(context)

        anim_pose_off, self.skeleton_resource_id = context.read_pointer(2)

        # read anim pose
        cpu_reader.set_pos(cpu_data_pos + anim_pose_off)
        magic = cpu_reader.read_uint() # ANIM
        unk = cpu_reader.read_uint()
        first_blend_leaf = cpu_reader.read_uint()
        self.duration = cpu_reader.read_float()
        self.fps = cpu_reader.read_float()
        bones_num = cpu_reader.read_ushort()
        attributes_num = cpu_reader.read_ushort()
        frames_number = cpu_reader.read_ushort()
        blend_branches_num = cpu_reader.read_ushort()

        constant_rotation_frames_num = cpu_reader.read_ushort()
        constant_position_frames_num = cpu_reader.read_ushort()
        constant_scale_frames_num = cpu_reader.read_ushort()
        constant_attribute_frames_num = cpu_reader.read_ushort()
        rotation_frames_num = cpu_reader.read_ushort()
        position_frames_num = cpu_reader.read_ushort()
        scale_frames_num = cpu_reader.read_ushort()
        attribute_frames_num = cpu_reader.read_ushort()

        rotation_type, position_type, scale_type, attribute_type = cpu_reader.read_bytes(4)

        rotation_anim_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()
        position_anim_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()
        scale_anim_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()
        attribute_anim_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()
        joint_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()
        blend_branch_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()
        blend_leaf_pos = cpu_data_pos + anim_pose_off + cpu_reader.read_ushort()
        command_pos = cpu_reader.get_pos() + cpu_reader.read_ushort()

        # Read frame commands
        cpu_reader.set_pos(command_pos)
        self.constant_rotation_frame_commands = [cpu_reader.read_uint() for _ in range(constant_rotation_frames_num)]
        self.constant_position_frame_commands = [cpu_reader.read_uint() for _ in range(constant_position_frames_num)]
        self.constant_scale_frame_commands = [cpu_reader.read_uint() for _ in range(constant_scale_frames_num)]
        self.constant_attribute_frame_commands = [cpu_reader.read_uint() for _ in range(constant_attribute_frames_num)]
        self.rotation_frame_commands = [cpu_reader.read_uint() for _ in range(rotation_frames_num)]
        self.position_frame_commands = [cpu_reader.read_uint() for _ in range(position_frames_num)]
        self.scale_frame_commands = [cpu_reader.read_uint() for _ in range(scale_frames_num)]
        self.attribute_frame_commands = [cpu_reader.read_uint() for _ in range(attribute_frames_num)]

        # Read joints
        cpu_reader.set_pos(joint_pos)
        self.constant_rotation_joints = [cpu_reader.read_ushort() for _ in range(constant_rotation_frames_num)]
        self.constant_position_joints = [cpu_reader.read_ushort() for _ in range(constant_position_frames_num)]
        self.constant_scale_joints = [cpu_reader.read_ushort() for _ in range(constant_scale_frames_num)]
        self.constant_attribute_indices = [cpu_reader.read_ushort() for _ in range(constant_attribute_frames_num)]
        self.rotation_joints = [cpu_reader.read_ushort() for _ in range(rotation_frames_num)]
        self.position_joints = [cpu_reader.read_ushort() for _ in range(position_frames_num)]
        self.scale_joints = [cpu_reader.read_ushort() for _ in range(scale_frames_num)]
        self.attribute_indices = [cpu_reader.read_ushort() for _ in range(attribute_frames_num)]

        # Read rotation anim
        cpu_reader.set_pos(rotation_anim_pos)
        self.rotation_anim = cpu_reader.read_bytes(constant_rotation_frames_num * 6)

        # Read position anim
        cpu_reader.set_pos(position_anim_pos)
        self.position_anim = cpu_reader.read_bytes(SlAnim.calculate_stream_size(self.constant_position_frame_commands, 3))

        # Read scale anim
        cpu_reader.set_pos(scale_anim_pos)
        self.scale_anim = cpu_reader.read_bytes(SlAnim.calculate_stream_size(self.constant_scale_frame_commands, 3))

        # Read attribute anim
        cpu_reader.set_pos(attribute_anim_pos)
        self.attribute_anim = cpu_reader.read_bytes(SlAnim.calculate_stream_size(self.constant_attribute_frame_commands, 3))

        # Read blend branches
        for i in range(blend_branches_num):
            cpu_reader.set_pos(blend_branch_pos + (i * 16))
            blend_branch = SlAnimBlendBranch.read(context)

            blend_leaf_pos = cpu_data_pos + anim_pose_off + cpu_reader.read_uint()

            cpu_reader.set_pos(blend_leaf_pos)
            blend_branch.leaf = SlAnimBlendLeaf.read(context)

            size = cpu_reader.read_ushort()

            cpu_reader.set_pos(blend_leaf_pos + 40)
            blend_branch.leaf.data = cpu_reader.read_bytes(size - 40)

            self.blend_branches.append(blend_branch)

        return self

    def __init__(self):
        self.skeleton_resource_id: int = 0
        self.duration: float = 0
        self.fps: float = 0
        self.constant_rotation_frame_commands: List[int] = []
        self.constant_position_frame_commands: List[int] = []
        self.constant_scale_frame_commands: List[int] = []
        self.constant_attribute_frame_commands: List[int] = []
        self.rotation_frame_commands: List[int] = []
        self.position_frame_commands: List[int] = []
        self.scale_frame_commands: List[int] = []
        self.attribute_frame_commands: List[int] = []
        self.constant_rotation_joints: List[int] = []
        self.constant_position_joints: List[int] = []
        self.constant_scale_joints: List[int] = []
        self.constant_attribute_indices: List[int] = []
        self.rotation_joints: List[int] = []
        self.position_joints: List[int] = []
        self.scale_joints: List[int] = []
        self.attribute_indices: List[int] = []
        self.rotation_anim: bytes = b""
        self.position_anim: bytes = b""
        self.scale_anim: bytes = b""
        self.attribute_anim: bytes = b""
        self.blend_branches: List[SlAnimBlendBranch] = []
