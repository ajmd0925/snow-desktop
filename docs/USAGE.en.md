# User guide

[简体中文](USAGE.md) | **English**

See the [README](../README.en.md) for installation, storage and uninstall instructions. The UI is in Simplified Chinese; corresponding labels appear below.

## Start and exit

The winter workshop panel opens at startup. Click the tray snowflake to reopen it. Its menu provides snowfall, clearing, decoration mode, hide/restore, save and exit actions.

Mouse input passes through by default. Enable **装饰模式** (Decoration mode) to arrange objects; press Esc or disable the mode afterward to restore click-through input. While editing, the overlay receives desktop mouse input and can temporarily interfere with clicking other applications.

**停雪** (Stop snow) stops new snowfall; existing airborne snow continues falling. Minimum intensity still produces light snow. **收起装饰** (Hide decorations) hides the scene, retains positions and pauses physics. The panel's `—` hides the panel only; choose **退出** (Exit) to stop the app.

## Snow and windows

The **落雪** (Snowfall) page adjusts intensity, wind and **也落在窗口前方** (Snow in front of windows). By default, snow appears in gaps between windows, keeping application contents clear. Steady-snow mode reduces adaptive quality changes and can increase CPU usage.

Window snow follows slow movement; shaking, shrinking, closing or minimizing a window releases snow. Ledges hidden behind other windows do not receive new snow. Window-content and title-bar clipping approximate occlusion, rather than providing actual independent-window stacking.

Use **铺一层新雪** (Lay fresh snow) to start playing quickly. **清扫积雪** (Clear snow) removes accumulated and airborne snow while retaining decorations.

## Build snowballs and snowmen

1. Enable decoration mode and hold the left button while dragging over snow to gather a ball. Clicking empty space or moving only slightly does not gather snow. Right-button dragging does not gather it.
2. Release to place the ball. A quick sideways release can roll it briefly and collect more snow. Free balls can push other balls without merging.
3. Drag a ball near the top of another and release to stack two, three or more layers.
4. Drag a new ball from the workshop or add a ready-made snowman. Add hats, scarves, mittens, carrots, faces, branches, pipes and brooms.
5. Accessories dropped onto a ball, snowman or tree form a group but can still be picked up individually. Use the context menu's select-group action or drag the main body to move a whole group.
6. Scale the selection with the wheel or panel controls. A short right-click on a decoration opens its menu; empty-space clicks and right-button drags do not. Delete/Backspace or the panel's delete button removes the selection. Deleting a root removes its accessories too.

Release near a window's top edge to attach, or choose a target window in the workshop. Attached objects follow the window; closing it detaches them while retaining their positions.

**放到窗口下面** (Place below window) moves an entire snowman below the selected window and follows its movement. Normal content clipping already works without this optional placement action.

## Lights, trees and the snowplow

The **灯光** (Lights) page offers free hanging arcs, window-top strings and strings around a window. Select a target window for the latter two. Choose round, mini, retro-drop or icicle bulbs; multicolor, warm-white, ice-blue, red/white or custom colors; and twinkle, chase or steady illumination.

Click **挂起这串灯** (Hang these lights). Window-bound strings follow position and size changes. Free strings can be dragged and scaled; apply the current style to an existing selected string.

Decorate trees with baubles, stars, candy, bows, gifts, an angel topper and snowflakes.

The snowplow patrols the floor automatically. Disable **自动巡游** (Automatic patrol) to drag it manually. It transfers actual accumulated snow, leaves a cleared path and pushes free snowballs. Snow spray appears when the blade meets snow. A wide enough window ledge can also hold a bound snowplow.

## Layouts and notes

Restore a bundled layout from the list, or enter a name and click **保存** (Save). Autosave runs approximately every 45 seconds and on normal exit. Saves include objects, grouping, positions, sizes, bindings, lights and snowfall settings, but not the complete snow simulation.

**打开冬日便签** (Open winter notes) in the panel or tray opens two editable notes. Closing a note hides it without discarding its text. Notes close with the app; their contents live in `data/notes/`. The usual Windows launcher opens them by default; module startup can use `--demo-windows`.

## Command-line options

Run the module from the project folder. On Windows, first set `$env:PYTHONPATH = "$PWD\src"`; on Linux, use the launcher script.

| Option | Effect |
| --- | --- |
| `--demo-windows` | Open the two editable notes |
| `--fresh` | Skip restoring autosave for this session; does not delete saves |
| `--empty` | Skip initial default decorations; combine with `--fresh` for an empty scene |
| `--no-save` | Disable autosave and persisted notes; explicit manual layout saves remain possible |
| `--quit-after 10` | Exit after ten seconds for testing |

Pass these options through direct module startup. Windows `run-preview.bat` is the regular shortcut launcher.
