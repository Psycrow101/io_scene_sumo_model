import bpy

from .gui import gui

bl_info = {
    "name": "SumoEngine Model",
    "author": "Psycrow",
    "version": (0, 1, 0),
    "blender": (2, 81, 0),
    "location": "File > Import-Export",
    "description": "Import SumoEngine Model (.spc, .sp2)",
    "warning": "",
    "wiki_url": "",
    "support": 'COMMUNITY',
    "category": "Import-Export"
}

classes = (
    gui.SE_Import,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.TOPBAR_MT_file_import.append(gui.menu_func_import)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(gui.menu_func_import)

    for cls in classes:
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
