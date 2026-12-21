from .context import Context


class RenderSegmentCommand:

    @classmethod
    def read(cls, context: Context, render_commands_off: int):
        self = cls()

        cpu_reader = context.cpu_reader

        self.segment_idx = cpu_reader.read_ushort()
        self.pivot_joint = cpu_reader.read_short()
        self.material_index = cpu_reader.read_ushort()
        cpu_reader.read_ushort()
        self.work_pass_off = cpu_reader.read_uint()

        return self

    def __init__(self):
        self.render_cmd = 1

        self.segment_idx = 0
        self.pivot_joint = -1
        self.material_index = 0
        self.work_pass_off = 0


class TestVisibilityNoSphereCommand:

    @classmethod
    def read(cls, context: Context, render_commands_off: int):
        self = cls()

        cpu_reader = context.cpu_reader

        self.locator_idx = cpu_reader.read_short()
        self.visibility_idx = cpu_reader.read_short()
        self.lod_group = cpu_reader.read_short()
        self.lod_idx = cpu_reader.read_short()
        self.flags = cpu_reader.read_uint()
        self.calculate_cull_matrix = cpu_reader.read_uint() != 0
        self.branch_off = cpu_reader.read_uint()

        return self

    def __init__(self):
        self.render_cmd = 10

        self.locator_idx = -1
        self.visibility_idx = -1
        self.lod_group = -1
        self.lod_idx = 0
        self.flags = 0x11
        self.calculate_cull_matrix = False
        self.branch_off = 0


class CalcBindMatricesCommand:

    @classmethod
    def read(cls, context: Context, render_commands_off: int):
        self = cls()

        cpu_reader = context.cpu_reader

        if context.version > 27:
            bones_num = cpu_reader.read_uint()
            self.work_pass_off = cpu_reader.read_uint()
            self.work_res_off = cpu_reader.read_uint()
            joint_data_off = cpu_reader.read_uint()
            bind_data_off = cpu_reader.read_uint()

        else:
            bones_num = cpu_reader.read_short()
            cpu_reader.read_short()
            joint_data_off = cpu_reader.read_uint()
            bind_data_off = cpu_reader.read_uint()

        cpu_reader.set_pos(context._cpu_base_pos + render_commands_off + joint_data_off)
        for _ in range(bones_num):
            self.joints.append(cpu_reader.read_ushort())

        cpu_reader.set_pos(context._cpu_base_pos + render_commands_off + bind_data_off)
        for _ in range(bones_num):
            self.bind_data.append(cpu_reader.read_float(16))

        return self

    def __init__(self):
        self.render_cmd = 11

        self.work_pass_off = 0
        self.work_res_off = 0
        self.joints = []
        self.bind_data = []


render_command_map = {
    1: RenderSegmentCommand,
    10: TestVisibilityNoSphereCommand,
    11: CalcBindMatricesCommand,
}
