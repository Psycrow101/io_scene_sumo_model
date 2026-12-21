from enum import IntEnum
from typing import List

from .common import SlPlatform
from .context import Context
from .sl_cull_sphere import SlCullSphere
from .sl_resource import SlResourceHeader
from .render_cmd import render_command_map
from .io.reader import Reader


class SlPrimitiveType(IntEnum):
    Points        = 1
    LineLoop      = 2
    TriangleList  = 3
    TriangleStrip = 4
    TriangleFan   = 5


class SlStream:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        # TODO: big endian

        cpu_reader.read_bytes(8)
        context.read_pointer()

        self.entries_num, self.stride = cpu_reader.read_uint(2)
        self_off = context.read_pointer()

        if context.version == SlPlatform.Win64:
            context.read_pointer()

        self.data, self.use_gpu = context.read_stream(self.entries_num * self.stride)

        return self

    def __init__(self):
        self.primitive_type = SlPrimitiveType.TriangleList
        self.material_idx = 0
        self.entries_num = 0
        self.stride = 0
        self.data: bytes = b""
        self.use_gpu = False


class SlVertexDeclaration:
    pass


class SlModelSector:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        self.center = cpu_reader.read_float(3)
        self.extents = cpu_reader.read_float(3)
        self.index_offset = cpu_reader.read_uint()
        self.indices_num = cpu_reader.read_uint()
        self.vertex_offset = cpu_reader.read_uint()
        self.vertices_num = cpu_reader.read_uint()
        unk = cpu_reader.read_int()

        if context.version <= 27:
            self.vertices_num += 1

        return self

    def __init__(self):
        self.center = (0.0, 0.0, 0.0)
        self.extents = (0.5, 0.5, 0.5)
        self.index_offset: int = 0
        self.indices_num: int = 0
        self.vertex_offset: int = 0
        self.vertices_num: int = 0


class SlModelSegment:

    # TODO: sectors > 0
    def unpack_vertices(self):
        sector_vertices = []

        if not self.vertices_stream:
            return sector_vertices

        reader = Reader(self.vertices_stream.data)

        for sector in self.sectors:
            vertices = []
            reader.set_pos((self.vertex_start + sector.vertex_offset) * self.vertices_stream.stride)

            if self.vertices_stream.stride == 12:
                for _ in range(sector.vertices_num):
                    vec = reader.read_float(3)
                    vertices.append(vec)

            elif self.vertices_stream.stride == 16:
                for _ in range(sector.vertices_num):
                    vec = reader.read_float(3)
                    reader.read_float() # skip
                    vertices.append(vec)

            sector_vertices.append(vertices)

        return sector_vertices

    # TODO: sectors > 0
    def unpack_normals(self):
        sector_normals = []

        if not self.normals_stream:
            return sector_normals

        reader = Reader(self.normals_stream.data)

        for sector in self.sectors:
            normals = []
            reader.set_pos((self.vertex_start + sector.vertex_offset) * self.normals_stream.stride)

            if self.normals_stream.stride == 8:
                for _ in range(sector.vertices_num):
                    vec = reader.read_shortfloat(3)
                    reader.read_bytes(2) # skip
                    normals.append(vec)

            elif self.normals_stream.stride == 16:
                if self.normals_stream.use_gpu:
                    for _ in range(sector.vertices_num):
                        vec = reader.read_shortfloat(3)
                        # TODO:
                        reader.read_bytes(10) # skip
                        normals.append(vec)
                else:
                    for _ in range(sector.vertices_num):
                        vec = reader.read_float(3)
                        reader.read_bytes(4) # skip
                        normals.append(vec)

            elif self.normals_stream.stride == 32:
                for _ in range(sector.vertices_num):
                    vec = reader.read_float(3)
                    # TODO:
                    reader.read_bytes(20) # skip
                    normals.append(vec)

            sector_normals.append(normals)

        return sector_normals

    # TODO: sectors > 0
    def unpack_uvs(self):
        sector_uvs = []

        if not self.uvs_stream:
            return sector_uvs

        reader = Reader(self.uvs_stream.data)

        for sector in self.sectors:
            reader.set_pos((self.vertex_start + sector.vertex_offset) * self.uvs_stream.stride)

            if self.uvs_stream.stride == 4:
                uvs = [[]]
                for _ in range(sector.vertices_num):
                    vec = reader.read_shortfloat(2)
                    uvs[0].append(vec)

            else:
                groups_num = self.uvs_stream.stride // 4 - 1
                uvs = [[] for _ in range(groups_num)]
                for _ in range(sector.vertices_num):
                    reader.read_bytes(4) # skip
                    for idx in range(groups_num):
                        vec = reader.read_shortfloat(2)
                        uvs[idx].append(vec)

            sector_uvs.append(uvs)

        return sector_uvs

    # TODO: SlPrimitiveType
    # TODO: sectors > 0
    def unpack_indices(self):
        sector_indices = []

        if not self.indices_stream:
            return sector_indices

        reader = Reader(self.indices_stream.data)

        for sector in self.sectors:
            indices = []
            reader.set_pos((self.indices_start + sector.index_offset) * self.indices_stream.stride)

            if self.indices_stream.stride == 2:
                for _ in range(sector.indices_num // 3):
                    vec = reader.read_ushort(3)
                    indices.append(vec)

            elif self.indices_stream.stride == 4:
                for _ in range(sector.indices_num // 3):
                    vec = reader.read_uint(3)
                    indices.append(vec)

            sector_indices.append(indices)

        return sector_indices

    def unpack_weights(self):
        weights = []

        if not self.weights:
            return weights

        reader = Reader(self.weights)

        for _ in range(self.sectors[0].vertices_num):
            vec = reader.read_float(4)
            weights.append(vec)

        return weights

    def unpack_joints(self):
        joints = []

        if not self.joints:
            return joints

        reader = Reader(self.joints)

        for _ in range(self.sectors[0].vertices_num):
            vec = reader.read_uint(4)
            joints.append(vec)

        return joints

    def read_vertex_info(self, context: Context):
        cpu_reader = context.cpu_reader

        self.primitive_type = cpu_reader.read_uint()
        self.material_idx = cpu_reader.read_uint()
        self.vertex_start = cpu_reader.read_uint()
        self.indices_start = cpu_reader.read_uint()

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        if context.version >= SlPlatform.Android:
            sectors_off = context.read_pointer()
        else:
            self.read_vertex_info(context)
            sectors_num = cpu_reader.read_uint()
            sectors_off = context.read_pointer()

        # TODO: read SlVertexDeclaration
        vertex_declaration_off = context.read_pointer()

        self.vertices_stream = context.read_object(SlStream)
        self.normals_stream = context.read_object(SlStream)
        self.uvs_stream = context.read_object(SlStream)
        self.indices_stream = context.read_object(SlStream)

        weights_off, weights_use_gpu = context.read_stream_pointer()
        joints_off, joints_use_gpu = context.read_stream_pointer()

        # TODO:
        blendshapes_off = context.read_pointer()

        if context.version <= 19:
            context.read_pointer()

        if context.version >= SlPlatform.Android:
            self.read_vertex_info(context)
            sectors_num = cpu_reader.read_uint()
            cpu_reader.read_uint()

        self.sectors = context.load_objects_list(SlModelSector, sectors_off, sectors_num)

        prev_pos = cpu_reader.get_pos()

        if weights_off != 0:
            self.weights = context.load_stream(weights_off, self.sectors[0].vertices_num * 16, weights_use_gpu)

        if joints_off != 0:
            self.joints = context.load_stream(joints_off, self.sectors[0].vertices_num * 16, joints_use_gpu)

        cpu_reader.set_pos(prev_pos)

        return self

    def __init__(self):
        self.primitive_type = SlPrimitiveType.TriangleList
        self.material_idx = 0
        self.vertices_stream: SlStream = None
        self.normals_stream: SlStream = None
        self.uvs_stream: SlStream = None
        self.indices_stream: SlStream = None
        self.sectors: List[SlModelSector] = []
        self.weights: bytes = b""
        self.joints: bytes = b""


class SlModelResource:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        is_legacy_model = context.version <= 19

        self.resource_header = SlResourceHeader.read(context)

        prev_pos = cpu_reader.get_pos()
        self.name = context.load_string(self.resource_header.name_off)
        cpu_reader.set_pos(prev_pos)

        if not is_legacy_model:
            self.skeleton_resource_id = context.read_pointer()

        if context.version >= SlPlatform.Android:
            context.read_pointer(2) # skip joint/attribute array references
            segments_off = context.read_pointer()
            render_commands_off = context.read_pointer()
            cull_spheres_off = context.read_pointer()
            self.flags = cpu_reader.read_uint()
            self.joints_num = cpu_reader.read_uint()
            cpu_reader.read_uint() # skip attributes num
            segments_num = cpu_reader.read_uint()
            cull_spheres_num = cpu_reader.read_uint()

        else:
            self.flags = cpu_reader.read_uint()
            self.joints_num = cpu_reader.read_uint()

            if is_legacy_model:
                unk = context.read_pointer() #  world matrix?
                # TODO:
                # inverseWorldMatrices = context.LoadArrayPointer(self.joints_num, context.ReadMatrix);
                # jointRemapData = context.LoadArrayPointer(self.joints_num, context.ReadInt16);
                # attributes_num = cpu_reader.read_uint()
                # context.ReadPointer(); // attribute data
                # attributeRemapData = context.LoadArrayPointer(attributes_num, context.ReadInt16);

            else:
                cpu_reader.read_uint(3) # skip joint/attribute data

            segments_num = cpu_reader.read_uint()
            segments_off = context.read_pointer()
            render_commands_off = context.read_pointer()
            cull_spheres_num = cpu_reader.read_uint()
            cull_spheres_off = context.read_pointer()

        if not is_legacy_model:
            cull_sphere_attribute_idx = cpu_reader.read_int()
            cpu_reader.read_int() # -1
            entity_idx = cpu_reader.read_int()

        self.segments = context.load_objects_list(SlModelSegment, segments_off, segments_num)

        # TODO:
        # if (isLegacyModel)
        # {
        #     // calc bind matrices command wasn't used yet, not fixing it right now
        #     foreach (SlModelSegment segment in Segments)
        #     {
        #         segment.WeightBuffer = ArraySegment<byte>.Empty;
        #         segment.JointBuffer = ArraySegment<byte>.Empty;
        #     }
        # }

        if render_commands_off != 0:
            # TODO: older branch command offsets

            cmd_off = render_commands_off
            while True:
                cpu_reader.set_pos(context._cpu_base_pos + cmd_off)
                cmd_type, cmd_size = cpu_reader.read_ushort(2)
                if cmd_type == 2:
                    break

                # TODO: more render cmds
                cmd_cls = render_command_map.get(cmd_type)
                if cmd_cls:
                    self.render_cmds.append(cmd_cls.read(context, render_commands_off))

                cmd_off += cmd_size

        self.cull_spheres = context.load_objects_list(SlCullSphere, cull_spheres_off, cull_spheres_num)

        # PlatformResource = context.Platform == SlPlatform.WiiU && !isLegacyModel
        #     ? context.LoadObject<SlModelResourcePlatformWiiU>()
        #     : context.LoadObject<SlModelResourcePlatform>();

        return self

    def __init__(self):
        self.resource_header: SlResourceHeader = None
        self.name: str = ""
        self.flags: int = 0
        self.skeleton_resource_id: int = 0
        self.joints_num: int = 0
        self.segments: List[SlModelSegment] = []
        self.render_cmds = []
        self.cull_spheres: List[SlCullSphere] = []


class SlModel:

    @classmethod
    def read(cls, context: Context):
        self = cls()

        cpu_reader = context.cpu_reader

        is_legacy_model = context.version <= 19

        SlResourceHeader.skip(context)

        self.model_resource = context.read_object(SlModelResource)

        if not is_legacy_model:
            cpu_reader.align(16)
            self.cull_sphere = SlCullSphere.read(context)

        if context.version >= SlPlatform.Android:
            materials_off = context.read_pointer()
            context.read_pointer(2) # skeleton joints and attributes pointers
            work_area_off, work_area_use_gpu = context.read_stream_pointer()
            materials_num = cpu_reader.read_uint()
            cpu_reader.read_uint() # 1
            work_area_size = cpu_reader.read_uint()

            self.work_area = context.load_stream(work_area_off, work_area_size, work_area_use_gpu)

        else:
            materials_num = cpu_reader.read_uint()
            materials_off = context.read_pointer()

            context.read_pointer(2)

            if not is_legacy_model:
                cpu_reader.read_uint() # 1
            else:
                self.cull_sphere = context.read_object(SlCullSphere)

            if context.version > 27:
                work_area_size = cpu_reader.read_uint()
                self.work_area, work_area_use_gpu = context.read_stream(work_area_size)

        cpu_reader.set_pos(context._cpu_base_pos + materials_off)
        self.material_resource_ids = [context.read_pointer() for _ in range(materials_num)]

        # // Try to pull the skeleton from the definition node if we're on a version
        # // that doesn't serialize the skeleton reference.
        # if (isLegacyModel)
        # {
        #     SeGraphNode? node = context.LoadNode(Header.Id);
        #     var animator = node?.FindAncestorThatDerivesFrom<SeDefinitionAnimatorNode>();
        #     if (animator != null)
        #     {
        #         Resource.Skeleton = animator.Skeleton;
                
        #         // Also try to fixup the entity index
        #         SlSkeleton? skeleton = animator.Skeleton;
        #         if (skeleton != null)
        #         {
        #             string name = Path.GetFileNameWithoutExtension(node.ShortName);
        #             Resource.EntityIndex = skeleton.Joints.FindIndex(j =>
        #                 j.Name.Equals(name, StringComparison.InvariantCultureIgnoreCase));
        #         }
                
        #     }
        # }

        return self

    def __init__(self):
        self.model_resource: SlModelResource = None
        self.cull_sphere: SlCullSphere = None
        self.material_resource_ids: List[int] = []
        self.work_area: bytes = b""
