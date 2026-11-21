"""Standard searchable menu operator; supports Assign Shortcut from the menu."""
import bpy
from .circle_keymap import LABELS, standard_circle_map, user_bindings

_status_guide = None
_label_icons = bpy.types.UILayout.bl_rna.functions['label'].parameters['icon'].enum_items
_SIZE_ICON = 'EVENT_PAD_PAN' if 'EVENT_PAD_PAN' in _label_icons else 'VIEW_PAN'
del _label_icons
_PRIMARY_KEYS = {'CANCEL': 'ESC', 'DESELECT': 'LEFTMOUSE'}


def draw_status_guide(header, context):
    guide = header.layout.row(align=True)
    guide.alignment = 'LEFT'
    settings = context.window_manager.sphere_select_settings
    lock_label = "Surface Lock On" if settings.surface_lock else "Surface Lock Off"
    items = user_bindings(context)
    if items is not None:
        stock = standard_circle_map(context.window_manager.keyconfigs)
        labels = {item.identifier: item.name for item in stock.modal_event_values} if stock else {}
        labels['SURFACE_LOCK'] = lock_label
        for action in ('CANCEL', 'CONFIRM', 'ADD', 'SUBTRACT', 'SIZE', 'SELECT', 'DESELECT', 'SURFACE_LOCK'):
            shortcuts = [item for item, command in items if item.active and command == action]
            if not shortcuts:
                continue
            # Prefer a regular key, then a user change, then the primary default.
            item = min(shortcuts, key=lambda item: (
                item.type.startswith('NUMPAD_'),
                not item.is_user_modified,
                item.type != _PRIMARY_KEYS.get(action, item.type),
            ))
            if (action in {'ADD', 'SUBTRACT'} and not item.is_user_modified
                    and item.type in {'WHEELDOWNMOUSE', 'WHEELUPMOUSE'}):
                continue
            row = guide.row(align=True)
            row.alignment = 'LEFT'
            row.template_event_from_keymap_item(item, text=labels.get(action, LABELS[action]))
            guide.separator()
        return
    groups = (
        (('EVENT_ESC',), "Cancel"),
        (('EVENT_RETURN',), "Confirm"),
        ((_SIZE_ICON,), "Size"),
        (('MOUSE_LMB',), "Select"),
        (('EVENT_SHIFT', 'MOUSE_LMB'), "Deselect"),
        (('EVENT_L',), lock_label),
    )
    for i, (keys, action) in enumerate(groups):
        if i:
            guide.separator()
        row = guide.row(align=True)
        row.alignment = 'LEFT'
        for key in keys:
            row.label(icon=key)
        row.label(text=action)


def show_status_guide(workspace, session):
    global _status_guide
    workspace.status_text_set(draw_status_guide)
    _status_guide = workspace, session


def clear_status_guide(session=None):
    global _status_guide
    if _status_guide is None:
        return
    workspace, owner = _status_guide
    if session is not None and session != owner:
        return
    _status_guide = None
    try:
        workspace.status_text_set(None)
    except ReferenceError:
        if bpy.context.workspace:
            bpy.context.workspace.status_text_set(None)


class VIEW3D_OT_sphere_select_activate(bpy.types.Operator):
    bl_idname = 'view3d.sphere_select_activate'
    bl_label = 'Sphere Select'
    bl_description = 'Select with a temporary sphere brush, keeping the current toolbar tool'

    @classmethod
    def poll(cls, context):
        return context.area and context.area.type == 'VIEW_3D' and context.mode in {'EDIT_MESH', 'OBJECT', 'EDIT_POINTCLOUD'}

    def execute(self, context):
        region = next((r for r in context.area.regions if r.type == 'WINDOW'), None)
        if region is None:
            return {'CANCELLED'}
        with context.temp_override(region=region):
            result = bpy.ops.view3d.sphere_select('INVOKE_DEFAULT', wait_for_input=True,
                                                     continuous=True, operation='ADD')
        return {'CANCELLED'} if 'CANCELLED' in result else {'FINISHED'}


def draw_menu(self, context):
    self.layout.separator()
    self.layout.operator('view3d.sphere_select_activate')
