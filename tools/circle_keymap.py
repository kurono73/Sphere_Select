"""Sphere Select session keys, exposed in Blender's regular 3D View keymap."""
from types import SimpleNamespace
from pathlib import Path
import runpy
import bpy

MODIFIERS = ('shift', 'ctrl', 'alt', 'oskey', 'hyper')
LABELS = {
    'CANCEL': 'Finish', 'CONFIRM': 'Confirm', 'SELECT': 'Select',
    'DESELECT': 'Deselect', 'NOP': 'End Stroke',
    'ADD': 'Increase Size', 'SUBTRACT': 'Decrease Size', 'SIZE': 'Size',
    'SURFACE_LOCK': 'Toggle Surface Lock',
}
_SURFACE_LOCK = ('SURFACE_LOCK', 'L', 'PRESS', {})
_DEFAULTS = (
    ('CANCEL', 'ESC', 'PRESS', {'any': True}),
    ('CANCEL', 'RIGHTMOUSE', 'ANY', {'any': True}),
    ('CONFIRM', 'RET', 'PRESS', {'any': True}),
    ('CONFIRM', 'NUMPAD_ENTER', 'PRESS', {}),
    ('SELECT', 'LEFTMOUSE', 'PRESS', {}),
    ('DESELECT', 'LEFTMOUSE', 'PRESS', {'shift': True}),
    ('NOP', 'LEFTMOUSE', 'RELEASE', {'any': True}),
    ('DESELECT', 'MIDDLEMOUSE', 'PRESS', {}),
    ('NOP', 'MIDDLEMOUSE', 'RELEASE', {'any': True}),
    ('SUBTRACT', 'WHEELUPMOUSE', 'PRESS', {}),
    ('SUBTRACT', 'NUMPAD_MINUS', 'PRESS', {'repeat': True}),
    ('ADD', 'WHEELDOWNMOUSE', 'PRESS', {}),
    ('ADD', 'NUMPAD_PLUS', 'PRESS', {'repeat': True}),
    ('SIZE', 'TRACKPADPAN', 'ANY', {}),
)


def _binding_class(action, label):
    return type('VIEW3D_OT_sphere_select_session_' + action.lower(), (bpy.types.Operator,), {
        '__module__': __name__,
        'bl_idname': 'view3d.sphere_select_session_' + action.lower(),
        'bl_label': 'Sphere Select ' + label,
        'bl_options': {'INTERNAL'},
        # These entries are read by the running Sphere Select session.
        # The regular keymap must never consume them outside that session.
        'poll': classmethod(lambda cls, context: False),
        'execute': lambda self, context: {'CANCELLED'},
    })


CLASSES = tuple(_binding_class(action, label) for action, label in LABELS.items())
_ACTION_BY_ID = {cls.bl_idname: action for cls, action in zip(CLASSES, LABELS)}
_ID_BY_ACTION = {action: name for name, action in _ACTION_BY_ID.items()}
_installed = []


def standard_circle_map(configs):
    return configs.default.keymaps.get('View3D Gesture Circle') if configs.default else None


def _standard_defaults(configs):
    native = standard_circle_map(configs)
    if native is not None and len(native.keymap_items):
        return [
            (item.propvalue, item.type, item.value, {
                **{flag: getattr(item, flag) for flag in MODIFIERS if hasattr(item, flag)},
                'any': item.any, 'key_modifier': item.key_modifier,
                'direction': item.direction, 'repeat': item.repeat,
            })
            for item in native.keymap_items if item.active and item.propvalue in LABELS
        ]
    # Background Blender exposes the modal actions, but its preset items may
    # not be loaded. Read the copy shipped with this Blender installation.
    for resource in ('LOCAL', 'SYSTEM'):
        root = bpy.utils.resource_path(resource)
        if not root:
            continue
        path = Path(root) / 'scripts/presets/keyconfig/keymap_data/blender_default.py'
        if not path.is_file():
            continue
        try:
            _, _, data = runpy.run_path(str(path))['km_view3d_gesture_circle'](None)
            presets = [(action, event['type'], event['value'],
                        {k: v for k, v in event.items() if k not in {'type', 'value'}})
                       for action, event, _ in data['items'] if action in LABELS]
            if presets:
                return presets
        except (OSError, ImportError, KeyError, TypeError, ValueError):
            continue
    return _DEFAULTS


def register():
    configs = bpy.context.window_manager.keyconfigs
    if configs.addon is None:
        return
    keymap = configs.addon.keymaps.new(name='3D View', space_type='VIEW_3D')
    for action, key, value, flags in (*_standard_defaults(configs), _SURFACE_LOCK):
        item = keymap.keymap_items.new(_ID_BY_ACTION[action], key, value, **flags)
        _installed.append((keymap, item))
    configs.update()


def unregister():
    for keymap, item in reversed(_installed):
        keymap.keymap_items.remove(item)
    _installed.clear()


def user_bindings(context):
    config = context.window_manager.keyconfigs.user
    keymap = config.keymaps.get('3D View') if config else None
    if keymap is None:
        return None
    return [(item, _ACTION_BY_ID[item.idname]) for item in keymap.keymap_items
            if item.idname in _ACTION_BY_ID]


def bindings(context):
    items = user_bindings(context)
    if items is not None and _installed:
        return items
    return [(SimpleNamespace(type=key, value=value, **flags), action)
            for action, key, value, flags in (*_DEFAULTS, _SURFACE_LOCK)]


def action_for_event(items, event, held_keys):
    for item, action in items:
        if (not getattr(item, 'active', True) or item.type != event.type
                or (item.value != 'ANY' and item.value != event.value)
                or (getattr(event, 'is_repeat', False) and not getattr(item, 'repeat', False))):
            continue
        direction = getattr(item, 'direction', 'ANY')
        if direction != 'ANY' and direction != getattr(event, 'direction', 'ANY'):
            continue
        key_modifier = getattr(item, 'key_modifier', 'NONE')
        if key_modifier != 'NONE' and key_modifier not in held_keys:
            continue
        if getattr(item, 'any', False) or all(
            getattr(item, flag, False) in (-1, bool(getattr(event, flag, False))) for flag in MODIFIERS
        ):
            return action
    return None


def hover_operation(items, event, held_keys):
    # Preview what the normal paint button will do with the current modifiers.
    button = next((item.type for item, action in items if getattr(item, 'active', True)
                   and action == 'SELECT' and item.type.endswith('MOUSE')), 'LEFTMOUSE')
    modifiers = {flag: bool(getattr(event, flag, False)) for flag in MODIFIERS}
    if event.value == 'PRESS':
        for flag in MODIFIERS:
            if event.type in {'LEFT_' + flag.upper(), 'RIGHT_' + flag.upper()}:
                modifiers[flag] = True
    click = SimpleNamespace(type=button, value='PRESS', **modifiers)
    return 'SUB' if action_for_event(items, click, held_keys) == 'DESELECT' else 'ADD'
