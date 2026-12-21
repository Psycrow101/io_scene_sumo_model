import bpy
import bmesh
import os

from bpy_extras.image_utils import load_image
from bpy_extras import node_shader_utils
from mathutils import Matrix, Quaternion, Vector

from ..types.spc import SPC, SlResourceType
from ..types.sl_anim import SlAnim
from ..types.sl_anim_decode import SlAnimDecoder
from ..types.sl_material import SlMaterial2
from ..types.sl_model import SlModel, SlModelResource, SlModelSegment
from ..types.sl_skeleton import SlSkeleton
from ..types.sl_texture import SlTexture
from ..types.sl_resource import SlResource
from ..types.render_cmd import *

ORIENTED_MATRIX = Matrix(((1.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, -1.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 1.0)))


class SpcImporter:

    def import_animation(self, resource: SlResource, arm_obj):
        asset: SlAnim = resource.asset

        if not asset.blend_branches:
            return None

        decoded = SlAnimDecoder.decode(asset)

        # Total number of frames is implied by the blend branches (each branch
        # contributes one basis frame + NumFrames animated frames).
        frame_count = max((b.frames_off + b.frames_num + 1) for b in asset.blend_branches)
        fps = int(round(asset.fps)) or 30

        action = bpy.data.actions.new(name=os.path.basename(resource.name.split("|")[-1]).split(".")[0])
        # Assigning Action.frame_range (manual frame range) is supported since Blender 3.1.
        if bpy.app.version >= (3, 1, 0):
            action.frame_range = (0.0, float(frame_count - 1))
        action.use_fake_user = True

        if arm_obj.animation_data is None:
            arm_obj.animation_data_create()
        arm_obj.animation_data.action = action

        if bpy.context.scene.render.fps != fps:
            bpy.context.scene.render.fps = fps

        # Blender 4.4+ stores fcurves in layered actions (slot/channelbag).
        if bpy.app.version < (4, 4, 0):
            action_fcurves = action.fcurves
            action_groups = action.groups
        else:
            slot = action.slots.new(id_type='OBJECT', name=arm_obj.name)
            layer = action.layers.new('Layer')
            strip = layer.strips.new(type='KEYFRAME')
            channelbag = strip.channelbag(slot, ensure=True)
            action_fcurves = channelbag.fcurves
            action_groups = channelbag.groups
            arm_obj.animation_data.action_slot = slot

        def set_keyframe(curves, frame, values):
            for i, curve in enumerate(curves):
                curve.keyframe_points.add(1)
                point = curve.keyframe_points[-1]
                point.co = frame, values[i]
                point.interpolation = 'LINEAR'

        def sample_quat(keys, frame, default):
            if not keys:
                return default
            frames = sorted(keys)
            if frame <= frames[0]:
                return Quaternion(keys[frames[0]])
            if frame >= frames[-1]:
                return Quaternion(keys[frames[-1]])
            for i in range(len(frames) - 1):
                f0, f1 = frames[i], frames[i + 1]
                if f0 <= frame <= f1:
                    t = (frame - f0) / (f1 - f0)
                    return Quaternion(keys[f0]).slerp(Quaternion(keys[f1]), t)
            return default

        def sample_vec(keys, frame, default):
            if not keys:
                return default
            frames = sorted(keys)
            if frame <= frames[0]:
                return Vector(keys[frames[0]])
            if frame >= frames[-1]:
                return Vector(keys[frames[-1]])
            for i in range(len(frames) - 1):
                f0, f1 = frames[i], frames[i + 1]
                if f0 <= frame <= f1:
                    t = (frame - f0) / (f1 - f0)
                    return Vector(keys[f0]).lerp(Vector(keys[f1]), t)
            return default

        # --- bones ------------------------------------------------------------
        for joint_idx, bone in enumerate(arm_obj.data.bones):
            pbone = arm_obj.pose.bones[joint_idx]
            pbone.rotation_mode = 'QUATERNION'

            # Animation channels hold the joint's local transform relative to
            # its parent, so the pose basis must be computed relative to the
            # bone's rest-pose LOCAL (parent-relative) matrix, not its
            # armature-space matrix. Using the armature-space one only happens
            # to work for root bones.
            if bone.parent:
                rest_local = bone.parent.matrix_local.inverted() @ bone.matrix_local
            else:
                rest_local = bone.matrix_local
            rest_local_inv = rest_local.inverted()

            rest_quat = rest_local.to_quaternion()
            rest_pos = rest_local.to_translation()
            rest_scale = rest_local.to_scale()

            # Animation channels for this joint; constant values become a single
            # keyframe at frame 0.
            rot_keys = decoded["rotation"].get(joint_idx, {})
            pos_keys = decoded["position"].get(joint_idx, {})
            scale_keys = decoded["scale"].get(joint_idx, {})

            if joint_idx in decoded["constant_rotation"]:
                rot_keys = {0: decoded["constant_rotation"][joint_idx]}
            if joint_idx in decoded["constant_position"]:
                pos_keys = {0: decoded["constant_position"][joint_idx]}
            if joint_idx in decoded["constant_scale"]:
                scale_keys = {0: decoded["constant_scale"][joint_idx]}

            sample_frames = sorted(set(rot_keys) | set(pos_keys) | set(scale_keys))
            if not sample_frames:
                continue

            group = action_groups.new(name=bone.name)
            data_path = 'pose.bones["%s"].' % bone.name

            curves_rot = []
            curves_loc = []
            curves_scale = []
            if rot_keys:
                curves_rot = [action_fcurves.new(data_path=data_path + "rotation_quaternion", index=i)
                              for i in range(4)]
            if pos_keys:
                curves_loc = [action_fcurves.new(data_path=data_path + "location", index=i)
                              for i in range(3)]
            if scale_keys:
                curves_scale = [action_fcurves.new(data_path=data_path + "scale", index=i)
                                for i in range(3)]
            for curve in curves_rot + curves_loc + curves_scale:
                curve.group = group

            prev_quat = None
            for frame in sample_frames:
                q = sample_quat(rot_keys, frame, rest_quat)
                p = sample_vec(pos_keys, frame, rest_pos)
                s = sample_vec(scale_keys, frame, rest_scale)

                # Matrix.LocRotScale() was added in Blender 3.0.
                if bpy.app.version >= (3, 0, 0):
                    animated_local = Matrix.LocRotScale(p, q, s)
                else:
                    animated_local = (
                        Matrix.Translation(p)
                        @ q.to_matrix().to_4x4()
                        @ Matrix.Diagonal((s[0], s[1], s[2], 1.0))
                    )

                # Pose basis: rest_local^-1 @ animated_local
                matrix_basis = rest_local_inv @ animated_local
                location, rotation, scale = matrix_basis.decompose()

                # Only key the channels that actually have a key on this frame.
                if frame in pos_keys:
                    set_keyframe(curves_loc, frame, location)
                if frame in rot_keys:
                    # Keep quaternion signs consistent so Blender's slerp
                    # between keyframes always takes the short path.
                    if prev_quat is not None and rotation.dot(prev_quat) < 0.0:
                        rotation.negate()
                    prev_quat = rotation.copy()
                    set_keyframe(curves_rot, frame, rotation)
                if frame in scale_keys:
                    set_keyframe(curves_scale, frame, scale)

            for curve in curves_rot + curves_loc + curves_scale:
                curve.update()

        # --- attributes (custom properties) -----------------------------------
        self.import_animation_attributes(decoded, resource, arm_obj)

        return action

    def import_animation_attributes(self, decoded, resource: SlResource, arm_obj):
        asset = resource.asset
        if not asset.skeleton_resource_id:
            return

        skeleton_res = self.resources_map.get(asset.skeleton_resource_id)
        if skeleton_res is None:
            return

        skeleton: SlSkeleton = skeleton_res.asset
        entity_names = skeleton.entity_names
        attribute_names = skeleton.attribute_names

        def prop_name(attr_idx):
            entity = entity_names[attr_idx] if attr_idx < len(entity_names) else ""
            attr = attribute_names[attr_idx] if attr_idx < len(attribute_names) else "attr"
            name = ("%s.%s" % (entity, attr)) if entity else attr

            # Blender caps IDProperty names at 63 characters. Keep a unique
            # numeric suffix (the attribute index) so names never collide even
            # after truncation.
            suffix = "_%d" % attr_idx
            if len(name) + len(suffix) > 63:
                name = name[:63 - len(suffix)]
            return name + suffix

        # constant attributes
        for attr_idx, value in decoded["constant_attribute"].items():
            name = prop_name(attr_idx)
            arm_obj[name] = value
            arm_obj.keyframe_insert(data_path='["%s"]' % name, frame=0)

        # animated attributes
        for attr_idx, frames in decoded["attribute"].items():
            name = prop_name(attr_idx)
            for frame, value in frames.items():
                arm_obj[name] = value
                arm_obj.keyframe_insert(data_path='["%s"]' % name, frame=frame)

    def import_texture(self, resource: SlResource):
        image = self.textures_map.get(resource.id)
        if image:
            return image

        asset: SlTexture = resource.asset
        _, _, image_name = self.parse_resource_name(resource.name)

        image = bpy.data.images.new(
            image_name,
            width=asset.width,
            height=asset.height,
        )
        image.source = 'FILE'
        image.filepath = resource.name
        image.pack(data=asset.data, data_len=len(asset.data))

        self.textures_map[resource.id] = image
        return image

    def import_material(self, resource: SlResource):
        material = self.materials_map.get(resource.id)
        if material:
            return material

        material = self.create_material(resource)
        self.materials_map[resource.id] = material
        return material

    def create_material(self, resource: SlResource):
        asset: SlMaterial2 = resource.asset

        _, _, object_name = self.parse_resource_name(resource.name)

        material = bpy.data.materials.new(name=object_name)
        mat_wrap = node_shader_utils.PrincipledBSDFWrapper(material, is_readonly=False)
        mat_wrap.roughness = 1.0

        # TODO: all textures
        for sampler in asset.samplers:
            if not sampler:
                continue

            texture_node = self.resources_map.get(sampler.texture_resource_id)

            if texture_node:
                if sampler.name in ("gAlbedoTexture", "gDiffuseTexture"):
                    matnode_texture = mat_wrap.base_color_texture
                    matnode_texture.image = self.import_texture(texture_node)
                    material.node_tree.links.new(matnode_texture.node_image.outputs['Alpha'], mat_wrap.node_principled_bsdf.inputs['Alpha'])
                # elif sampler.name == "gNormalTexture":
                #     matnode_normalmap_texture = mat_wrap.normalmap_texture
                #     matnode_normalmap_texture.image = self.import_texture(texture_node)
                else:
                    matnode_texture = material.node_tree.nodes.new(type='ShaderNodeTexImage')
                    matnode_texture.image = self.import_texture(texture_node)

        return material

    @staticmethod
    def parse_resource_name(res_name):
        path_part, sep, name_part = res_name.partition(":")

        if not sep and "|" in res_name:
            path_part, name_part = "", res_name

        path_parts = [p for p in path_part.replace("\\", "/").split("/") if p]
        name_parts = [p for p in name_part.split("|") if p]

        if name_parts:
            object_name = name_parts[-1]
        elif path_parts:
            object_name = path_parts.pop()
        else:
            object_name = res_name

        return path_parts, name_parts, object_name

    @staticmethod
    def _strip_blender_suffix(name):
        stem, dot, suffix = name.rpartition(".")
        if dot and len(suffix) == 3 and suffix.isdigit():
            return stem
        return name

    @classmethod
    def find_child_collection(cls, parent, name):
        collection = parent.children.get(name)
        if collection is not None:
            return collection

        base = name[:63]
        for child in parent.children:
            stem = cls._strip_blender_suffix(child.name)
            if stem == base:
                return child
            if len(name) > 63 and len(stem) >= 56 and name.startswith(stem):
                return child
        return None

    def get_or_create_child_collection(self, parent, name, color_tag=None):
        key = (parent.as_pointer(), name)
        collection = self.collections_map.get(key)
        if collection is None:
            collection = self.find_child_collection(parent, name)
        if collection is None:
            collection = bpy.data.collections.new(name)
            parent.children.link(collection)
        self.collections_map[key] = collection

        # Collection color tags were added in Blender 2.91.
        if color_tag and bpy.app.version >= (2, 91, 0) and collection.color_tag == 'NONE':
            collection.color_tag = color_tag

        return collection

    def get_or_create_collection_tree(self, res_name, context):
        path_parts, name_parts, object_name = self.parse_resource_name(res_name)

        collection = context.scene.collection
        for part in path_parts:
            collection = self.get_or_create_child_collection(collection, part)

        for part in name_parts[:-1]:
            collection = self.get_or_create_child_collection(collection, part, 'COLOR_05')

        return collection, object_name

    def import_skeleton(self, resource: SlResource, context):
        arm_obj = self.skeleton_map.get(resource.id)
        if arm_obj:
            return arm_obj

        asset: SlSkeleton = resource.asset

        _, _, object_name = self.parse_resource_name(resource.name)

        arm = bpy.data.armatures.new(object_name)

        arm_obj = bpy.data.objects.new(object_name, arm)
        arm_obj.show_in_front = True

        context.scene.collection.objects.link(arm_obj)
        context.view_layer.objects.active = arm_obj

        bpy.ops.object.mode_set(mode='EDIT')

        for idx in range(len(asset.joint_names)):
            bone = arm.edit_bones.new(asset.joint_names[idx])
            bone.head = (0, 0, 0)
            bone.tail = (0, 0, 0.1)

            mat = asset.joint_matrices[idx]
            mat = Matrix((mat[0:4], mat[4:8], mat[8:12], mat[12:16])).transposed()
            # TODO: save scale

            parent_idx = asset.joint_parents[idx]
            if parent_idx > -1:
                bone.parent = arm.edit_bones[parent_idx]

            bone.matrix = mat

        bpy.ops.object.mode_set(mode='OBJECT')
        context.scene.collection.objects.unlink(arm_obj)

        self.skeleton_map[resource.id] = arm_obj
        return arm_obj

    def import_mesh(self, sl_seg: SlModelSegment, context, name="mesh"):
        mesh = bpy.data.meshes.new(name)

        # TODO: sectors num > 0
        vertices = sl_seg.unpack_vertices()[0]
        triangles = sl_seg.unpack_indices()[0]
        mesh.from_pydata(vertices, [], triangles)

        normals = sl_seg.unpack_normals()
        if normals:
            normals = normals[0]
            if bpy.app.version < (4, 1, 0):
                mesh.use_auto_smooth = True
            mesh.normals_split_custom_set_from_vertices(normals)

        uvs = sl_seg.unpack_uvs()
        if uvs:
            uvs = uvs[0]

            bm = bmesh.new()
            bm.from_mesh(mesh)
            bm.faces.ensure_lookup_table()

            for se_uv in uvs:
                uv_layer = bm.loops.layers.uv.new()
                for face in bm.faces:
                    for loop in face.loops:
                        vert_index = loop.vert.index
                        uv = se_uv[vert_index]
                        loop[uv_layer].uv = (uv[0], 1 - uv[1])

            bm.to_mesh(mesh)

        mesh.validate()
        mesh.update()

        mesh_obj = bpy.data.objects.new(name, mesh)

        return mesh_obj

    def import_data(self, context, options):

        for res in self.spc.resources:
            if res.type == SlResourceType.SlModel:
                asset: SlModel = res.asset
                sl_model_res: SlModelResource = asset.model_resource

                collection, object_name = self.get_or_create_collection_tree(res.name, context)
                mesh_collection = self.get_or_create_child_collection(collection, object_name, 'COLOR_02')

                render_cmds = {}
                render_seg_cmds = {}
                for cmd in sl_model_res.render_cmds:
                    render_seg_cmds[cmd.render_cmd] = cmd
                    if cmd.render_cmd == 1:
                        render_cmds[cmd.segment_idx] = render_seg_cmds
                        render_seg_cmds = {}

                # root object
                if sl_model_res.skeleton_resource_id:
                    skeleton_res = self.resources_map[sl_model_res.skeleton_resource_id]
                    root_obj = self.import_skeleton(skeleton_res, context)
                    root_obj.matrix_local = ORIENTED_MATRIX
                    skeleton_collection, _ = self.get_or_create_collection_tree(skeleton_res.name, context)
                    if skeleton_collection.objects.get(root_obj.name) is None:
                        skeleton_collection.objects.link(root_obj)
                    use_armature = True

                else:
                    root_obj = bpy.data.objects.new(object_name, None)
                    root_obj.matrix_local = ORIENTED_MATRIX
                    collection.objects.link(root_obj)
                    use_armature = False

                # meshes
                for seg_idx, sl_seg in enumerate(sl_model_res.segments):
                    render_seg_cmds = render_cmds[seg_idx]

                    if options.get("skip_lod"):
                        cmd: TestVisibilityNoSphereCommand = render_seg_cmds.get(10)
                        if cmd and cmd.lod_idx > 0:
                            continue

                    mesh_obj = self.import_mesh(sl_seg, context, object_name)
                    mesh_obj.parent = root_obj

                    # lod
                    cmd: TestVisibilityNoSphereCommand = render_seg_cmds.get(10)
                    if cmd and not options.get("skip_lod"):
                        lod_collection_name = "%s.lod%d" % (mesh_collection.name, cmd.lod_idx)
                        lod_collection = self.get_or_create_child_collection(mesh_collection, lod_collection_name, 'COLOR_07')
                        lod_collection.objects.link(mesh_obj)

                    else:
                        mesh_collection.objects.link(mesh_obj)

                    # vertex groups
                    if sl_seg.weights:
                        weights = sl_seg.unpack_weights()
                        joints = sl_seg.unpack_joints()

                        cmd: CalcBindMatricesCommand = render_seg_cmds.get(11)
                        if cmd.joints:
                            vert_groups = [mesh_obj.vertex_groups.new(name=str(i)) for i in range(asset.model_resource.joints_num)]
                            for i in range(len(mesh_obj.data.vertices)):
                                for j in range(4):
                                    if weights[i][j] > 0.0:
                                        bone_idx = cmd.joints[joints[i][j]]
                                        vert_groups[bone_idx].add([i], weights[i][j], 'REPLACE')

                    # armature
                    if use_armature:
                        cmd: TestVisibilityNoSphereCommand = render_seg_cmds.get(10)
                        if cmd:
                            modifier = mesh_obj.modifiers.new(type='ARMATURE', name="Armature")
                            modifier.object = root_obj

                            if mesh_obj.vertex_groups:
                                for idx, bone in enumerate(root_obj.data.bones):
                                    mesh_obj.vertex_groups[idx].name = bone.name

                            if cmd.locator_idx > -1:
                                bone = root_obj.data.bones[cmd.locator_idx]
                                mesh_obj.parent_bone = bone.name
                                mesh_obj.parent_type = 'BONE'
                                mesh_obj.matrix_parent_inverse = Matrix.Translation((0, -bone.length, 0))

                    # material
                    material_resource_id = asset.material_resource_ids[sl_seg.material_idx]
                    material_node = self.resources_map[material_resource_id]
                    material = self.import_material(material_node)
                    mesh_obj.data.materials.append(material)

        if options.get("load_animations"):
            for res in self.spc.resources:
                if res.type == SlResourceType.SlAnim:
                    asset: SlAnim = res.asset

                    if asset.skeleton_resource_id:
                        skeleton_res = self.resources_map.get(asset.skeleton_resource_id)
                        if not skeleton_res:
                            continue

                        if skeleton_res.id not in self.skeleton_map:
                            arm_obj = self.import_skeleton(skeleton_res, context)
                            arm_obj.matrix_local = ORIENTED_MATRIX

                            collection, _ = self.get_or_create_collection_tree(skeleton_res.name, context)
                            if collection.objects.get(arm_obj.name) is None:
                                collection.objects.link(arm_obj)

                        self.import_animation(res, self.skeleton_map[skeleton_res.id])

    def load_file(self, filename):
        self.spc = SPC()
        self.spc.load_file(filename)

        # TODO: use definations
        self.resources_map = {res.id: res for res in self.spc.resources if res.is_resource}
        self.assets_dir = os.path.dirname(filename)

    def __init__(self):
        self.spc = None
        self.assets_dir = ""
        self.resources_map = {}
        self.textures_map = {}
        self.materials_map = {}
        self.skeleton_map = {}
        self.collections_map = {}


def load(context, filepath, options):
    spc_importer = SpcImporter()
    spc_importer.load_file(filepath)
    spc_importer.import_data(context, options)
    return {'FINISHED'}
