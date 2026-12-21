import bpy
from bpy.props import (
    BoolProperty,
    StringProperty,
    )
from bpy_extras.io_utils import (
    ImportHelper,
    )


class SE_Import(bpy.types.Operator, ImportHelper):
    bl_idname = "import_scene.sumo_engine"
    bl_label = "Import SumoEngine Model"
    bl_options = {'PRESET', 'UNDO'}

    filename_ext = ".spc"
    filter_glob: StringProperty(default="*.spc;*.sp2;*.mb*", options={'HIDDEN'})

    skip_lod: BoolProperty(
            name = "Skip LOD",
            description = "Skip LOD",
            default = True,
        )

    load_animations: BoolProperty(
            name = "Load Animations",
            description = "Load animations",
            default = True,
        )

    def execute(self, context):
        filepath = self.filepath
        options = {
            "skip_lod": self.skip_lod,
            "load_animations": self.load_animations,
        }

        from ..ops import spc_importer
        if not spc_importer.load(context, filepath, options):
            return {'CANCELLED'}

        return {'FINISHED'}


def menu_func_import(self, context):
    self.layout.operator(SE_Import.bl_idname,
                         text="Import SumoEngine Model (.spc, .sp2)")
