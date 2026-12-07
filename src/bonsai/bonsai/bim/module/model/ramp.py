# Bonsai - OpenBIM Blender Add-on
# Copyright (C) 2026
#
# This file is part of Bonsai.
#
# Bonsai is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Bonsai is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Bonsai.  If not, see <http://www.gnu.org/licenses/>.
#
# This file was generated with the assistance of an AI coding tool.

"""Parametric ramp flights.

A parametric ramp flight is an ``IfcRampFlight`` with a ``BBIM_Ramp`` pset
holding its run, rise, width and alignment. Its body is an ordinary layered
slab: the outline at the true sloped length, extruded down by its type's
material layers, with the placement tilted so the top surface runs from the
bottom of the flight to the top. Everything that works on layered slabs
(changing the type's layers, Edit Profile, openings, quantities) keeps
working; finishing an edit regenerates the outline and the tilt."""

import json
from math import atan

import bmesh
import bpy
import ifcopenshell
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.type
import ifcopenshell.util.element
import ifcopenshell.util.representation
import ifcopenshell.util.type
import ifcopenshell.util.unit
from mathutils import Vector

import bonsai.core.geometry
import bonsai.core.root
import bonsai.tool as tool
from bonsai.bim.ifc import IfcStore
from bonsai.bim.module.drawing import gizmos as gizmo
from bonsai.bim.module.drawing.gizmos import DimensionGizmoConfig
from bonsai.bim.module.model.decorator import PolylineDecorator, ProductDecorator
from bonsai.bim.module.model.polyline import PolylineOperator
from bonsai.bim.parametric_lifecycle import ParametricEditMixinBase

DEFAULT_THICKNESS = 0.2


def get_ramp_thickness(element: ifcopenshell.entity_instance) -> float:
    """The flight's thickness in metres: the sum of its material layers."""
    material = ifcopenshell.util.element.get_material(element, should_skip_usage=True)
    if material and material.is_a("IfcMaterialLayerSet"):
        thickness = sum(layer.LayerThickness for layer in material.MaterialLayers)
        if thickness:
            return thickness * ifcopenshell.util.unit.calculate_unit_scale(tool.Ifc.get())
    return DEFAULT_THICKNESS


def regenerate_ramp_preview(obj: bpy.types.Object) -> None:
    """Tilt ``obj`` and rebuild its mesh from its draft ramp props. Does NOT touch IFC."""
    element = tool.Ifc.get_entity(obj)
    if not element or not isinstance(obj.data, bpy.types.Mesh):
        return
    props = tool.Model.get_ramp_props(obj)
    frame = tool.Model.get_ramp_level_frame(obj.matrix_world)
    obj.matrix_world = tool.Model.get_ramp_matrix(frame, props.run, props.rise)

    thickness = get_ramp_thickness(element)
    outline = tool.Model.get_ramp_outline(props.run, props.rise, props.width, props.alignment)[:-1]
    bm = bmesh.new()
    top = [bm.verts.new((x, y, 0.0)) for x, y in outline]
    bottom = [bm.verts.new((x, y, -thickness)) for x, y in outline]
    bm.faces.new(top)
    bm.faces.new(bottom[::-1])
    for i in range(len(outline)):
        j = (i + 1) % len(outline)
        bm.faces.new((top[j], top[i], bottom[i], bottom[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def update_ramp_representation(obj: bpy.types.Object) -> None:
    """Write the flight's tilt, body and common properties to IFC from its props."""
    ifc_file = tool.Ifc.get()
    element = tool.Ifc.get_entity(obj)
    assert element
    props = tool.Model.get_ramp_props(obj)
    frame = tool.Model.get_ramp_level_frame(obj.matrix_world)
    obj.matrix_world = tool.Model.get_ramp_matrix(frame, props.run, props.rise)

    # The top surface lies on the line from bottom to top; the layers hang below it.
    usage = ifcopenshell.util.element.get_material(element, should_skip_usage=False)
    if usage and usage.is_a("IfcMaterialLayerSetUsage"):
        usage.LayerSetDirection = "AXIS3"
        usage.DirectionSense = "NEGATIVE"
        usage.OffsetFromReferenceLine = 0.0

    body = ifcopenshell.util.representation.get_context(ifc_file, "Model", "Body", "MODEL_VIEW")
    assert body
    representation = ifcopenshell.api.geometry.add_slab_representation(
        ifc_file,
        context=body,
        depth=get_ramp_thickness(element),
        direction_sense="NEGATIVE",
        polyline=tool.Model.get_ramp_outline(props.run, props.rise, props.width, props.alignment),
    )
    tool.Model.replace_object_ifc_representation(body, obj, representation)
    bonsai.core.geometry.edit_object_placement(tool.Ifc, tool.Geometry, tool.Surveyor, obj=obj)

    angle_scale = ifcopenshell.util.unit.calculate_unit_scale(ifc_file, "PLANEANGLEUNIT")
    unit_scale = ifcopenshell.util.unit.calculate_unit_scale(ifc_file)
    pset = tool.Pset.get_element_pset(element, "Pset_RampFlightCommon")
    if not pset:
        pset = ifcopenshell.api.pset.add_pset(ifc_file, product=element, name="Pset_RampFlightCommon")
    ifcopenshell.api.pset.edit_pset(
        ifc_file,
        pset=pset,
        properties={"Slope": atan(props.rise / props.run) / angle_scale, "ClearWidth": props.width / unit_scale},
    )


def make_parametric_ramp(obj: bpy.types.Object, data: dict) -> None:
    """Make the IfcRampFlight of ``obj`` a parametric ramp flight with ``data``
    (run, rise, width, alignment in SI units), placed at ``obj``'s origin and
    running in the horizontal direction of its X axis."""
    element = tool.Ifc.get_entity(obj)
    assert element
    props = tool.Model.get_ramp_props(obj)
    props.set_props_kwargs_from_ifc_data(tool.Model.convert_data_to_project_units(data, props.non_si_units_props))
    update_ramp_representation(obj)
    tool.Pset.write_bbim_data(element, "BBIM_Ramp", props.get_general_kwargs(convert_to_project_units=True))


class AddRamp(bpy.types.Operator, tool.Ifc.Operator):
    bl_idname = "bim.add_ramp"
    bl_label = "Add Ramp"
    bl_description = "Make the active ramp flight parametric, rising from its origin along its X axis"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        element = tool.Ifc.get_entity(obj) if obj else None
        return bool(element and element.is_a("IfcRampFlight") and not tool.Parametric.is_ramp(element))

    def _execute(self, context):
        obj = context.active_object
        model_props = tool.Model.get_model_props()
        defaults = tool.Model.get_ramp_props(obj)
        data = {
            "run": defaults.run,
            "rise": defaults.rise,
            "width": model_props.ramp_width,
            "alignment": model_props.ramp_alignment,
        }
        make_parametric_ramp(obj, data)
        return {"FINISHED"}


class RemoveRamp(bpy.types.Operator, tool.Ifc.Operator):
    bl_idname = "bim.remove_ramp"
    bl_label = "Remove Ramp Parameters"
    bl_description = "Keep the ramp flight's geometry but stop editing it as a parametric ramp"
    bl_options = {"REGISTER", "UNDO"}

    def _execute(self, context):
        obj = context.active_object
        element = tool.Ifc.get_entity(obj)
        assert element
        tool.Model.get_ramp_props(obj).is_editing = False
        pset = tool.Pset.get_element_pset(element, "BBIM_Ramp")
        ifcopenshell.api.pset.remove_pset(tool.Ifc.get(), product=element, pset=pset)
        return {"FINISHED"}


class _RampEditMixin(ParametricEditMixinBase):
    pset_name = "BBIM_Ramp"

    @classmethod
    def _is_element_type(cls, element: ifcopenshell.entity_instance) -> bool:
        return tool.Parametric.is_ramp(element)

    @classmethod
    def _get_props(cls, obj: bpy.types.Object):
        return tool.Model.get_ramp_props(obj)

    def _enable_targets(self, context: bpy.types.Context) -> set[str]:
        for obj in self._iter_targets(context):
            if (resolved := self._resolve(obj)) is None:
                continue
            element, props = resolved
            self._handle_drift_on_enable(obj)
            props.set_props_kwargs_from_ifc_data(
                json.loads(ifcopenshell.util.element.get_pset(element, self.pset_name, "Data"))
            )
            props.is_editing = True
        return {"FINISHED"}

    def _finish_targets(self, context: bpy.types.Context) -> set[str]:
        for obj in self._iter_targets(context):
            if (resolved := self._resolve(obj)) is None:
                continue
            element, props = resolved
            update_ramp_representation(obj)
            tool.Pset.write_bbim_data(element, self.pset_name, props.get_general_kwargs(convert_to_project_units=True))
            self._mark_type_thumbnail_dirty(element)
            self._handle_drift_on_finish(obj)
            props.is_editing = False
        return {"FINISHED"}

    def _cancel_targets(self, context: bpy.types.Context) -> set[str]:
        for obj in self._iter_targets(context):
            if (resolved := self._resolve(obj)) is None:
                continue
            element, props = resolved
            try:
                props.set_props_kwargs_from_ifc_data(
                    json.loads(ifcopenshell.util.element.get_pset(element, self.pset_name, "Data"))
                )
                body = tool.Geometry.get_body_representation(element)
                bonsai.core.geometry.switch_representation(tool.Ifc, tool.Geometry, obj=obj, representation=body)
                self._handle_drift_on_cancel(obj, element)
            finally:
                props.is_editing = False
        return {"FINISHED"}


EnableEditingRamp, FinishEditingRamp, CancelEditingRamp = tool.Parametric.build_edit_lifecycle(
    "ramp",
    _RampEditMixin,
    labels=(
        ("Enable Editing Ramp", "Edit the ramp flight's run, rise and width"),
        ("Finish Editing Ramp", "Apply the changes to the ramp flight"),
        ("Cancel Editing Ramp", "Discard the changes to the ramp flight"),
    ),
    module_name=__name__,
)


class GizmoRampEdition(bpy.types.GizmoGroup, gizmo.BaseParametricGizmoGroup):
    bl_idname = "OBJECT_GGT_bim_ramp_edition"
    bl_label = "Ramp Editing Gizmo"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_options = {"3D", "PERSISTENT"}

    enable_editing_operator = "bim.enable_editing_ramp"
    finish_editing_operator = "bim.finish_editing_ramp"
    cancel_editing_operator = "bim.cancel_editing_ramp"

    # Run and rise are measured in the flight's level frame, not along its
    # tilted axes, so their positions are set per frame below.
    dimension_gizmo_props = [
        DimensionGizmoConfig(attr_name="run", axis=(1, 0, 0), min_value=0.01),
        DimensionGizmoConfig(
            attr_name="rise",
            axis=(0, 0, 1),
            min_value=0.0,
            text_alignment="start",
            text_formatter=lambda p, rise: (
                f"{tool.Unit.format_distance(rise)} ({tool.Model.format_ramp_slope(p.run, rise)})"
            ),
        ),
        DimensionGizmoConfig(attr_name="width", axis=(0, 1, 0), min_value=0.01),
    ]

    props_getter = tool.Model.get_ramp_props
    gizmo_pref_name = "ramp"

    @classmethod
    def is_element_type(cls, element: ifcopenshell.entity_instance) -> bool:
        return tool.Parametric.is_ramp(element)

    def _update_dimension_gizmo_positions(self, context: bpy.types.Context, mw, props) -> None:
        frame = tool.Model.get_ramp_level_frame(mw)
        y0 = {"CENTER": -props.width / 2, "LEFT": 0.0, "RIGHT": -props.width}[props.alignment]
        self.set_dimension_gizmo_position("run", frame, Vector((0.0, y0 - self.GIZMO_OFFSET, 0.0)), (1, 0, 0))
        self.set_dimension_gizmo_position(
            "rise", frame, Vector((props.run + self.GIZMO_OFFSET, y0 - self.GIZMO_OFFSET, 0.0)), (0, 0, 1)
        )
        self.set_dimension_gizmo_position("width", frame, Vector((-self.GIZMO_OFFSET, y0, 0.0)), (0, 1, 0))

    def get_element_height(self, props) -> float:
        return max(props.rise, 0.0)


# Snaps to modelled geometry carry that geometry's height; plane and axis snaps don't.
_GEOMETRY_SNAPS = {"Vertex", "Edge", "Edge Center", "Edge Intersection", "Face", "Mix"}


class DrawPolylineRamp(bpy.types.Operator, PolylineOperator, tool.Ifc.Operator):
    """Draw a parametric ramp flight from its bottom to its top: click the
    bottom of its centre line, then the top. Both clicks snap, so the top can
    land on a landing or slab edge at another level. The header shows the
    run, rise, slope and sloped length while drawing; Tab cycles typed input
    of the run, the plan angle, the rise and the slope (%)."""

    bl_idname = "bim.draw_polyline_ramp"
    bl_label = "Draw Ramp Flight"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.space_data.type == "VIEW_3D"

    def __init__(self, *args, **kwargs):
        bpy.types.Operator.__init__(self, *args, **kwargs)
        PolylineOperator.__init__(self)
        self.input_options = ["D", "A", "RISE", "SLOPE"]
        self.input_ui = tool.Polyline.create_input_ui(input_options=self.input_options)
        self.instructions = {
            "Cycle Input": {"icons": True, "keys": ["EVENT_TAB"]},
            "Run Input": {"icons": True, "keys": ["EVENT_D"]},
            "Rise Input": {"icons": True, "keys": ["EVENT_R"]},
            "Slope Input": {"icons": True, "keys": ["EVENT_S"]},
            "Increment Angle": {"icons": True, "keys": ["EVENT_SHIFT", "MOUSE_MMB_SCROLL"]},
            "Modify Snap Point": {"icons": True, "keys": ["EVENT_M"]},
        }
        self.bottom = None
        self.height_input = None  # "RISE" or "SLOPE", whichever was typed last
        self.relating_type = None
        props = tool.Model.get_model_props()
        if props.relating_type_id:
            self.relating_type = tool.Ifc.get().by_id(int(props.relating_type_id))

    def recalculate_inputs(self, context):
        # Rise is a length like the polyline's own inputs; slope is a plain percentage.
        if self.number_input and self.input_type == "SLOPE":
            try:
                float(self.number_output)
            except ValueError:
                self.report({"WARNING"}, "The number typed is not valid.")
                return False
            self.input_ui.set_value("SLOPE", self.number_output)
            self.height_input = "SLOPE"
            return True
        is_valid = super().recalculate_inputs(context)
        if is_valid and self.input_type == "RISE":
            self.height_input = "RISE"
        return is_valid

    def get_snapped_point(self) -> Vector:
        """The point under the cursor (or typed), at the height of what it snaps to."""
        mouse = tool.Model.get_polyline_props().snap_mouse_point[0]
        x, y = self.input_ui.get_number_value("X"), self.input_ui.get_number_value("Y")
        if x is None or y is None:
            x, y = mouse.x, mouse.y
        if mouse.snap_type in _GEOMETRY_SNAPS:
            z = mouse.z
        elif self.bottom is not None:
            z = self.bottom.z
        else:
            z = tool.Root.get_default_container_elevation()
        return Vector((x, y, z))

    def get_top(self) -> Vector:
        """The top of the flight: the snapped point, unless a rise or slope was typed."""
        top = self.get_snapped_point()
        run = (top - self.bottom).to_2d().length
        value = self.input_ui.get_number_value(self.height_input) if self.height_input else None
        if isinstance(value, float):
            top.z = self.bottom.z + (value if self.height_input == "RISE" else run * value / 100)
        return top

    def get_readout(self) -> list[str]:
        if self.bottom is None:
            return ["Click the bottom of the ramp flight"]
        top = self.get_top()
        run, rise = (top - self.bottom).to_2d().length, top.z - self.bottom.z
        if run < 1e-6:
            return ["Click the top of the ramp flight"]
        slope = tool.Model.get_ramp_slope(run, rise)
        fmt = tool.Polyline.format_input_ui_units
        readout = [
            f"Run: {fmt(run)}",
            f"Rise: {fmt(rise)}",
            f"Slope: {tool.Model.format_ramp_slope(run, rise)}",
            f"Sloped length: {fmt(slope['sloped_length'])}",
        ]
        if (limit := tool.Model.get_model_props().ramp_max_slope) and abs(slope["percent"]) > limit:
            readout.append(f"Steeper than {limit:g} %")
        return readout

    def create_ramp(self, context: bpy.types.Context, top: Vector) -> None:
        frame, run, rise = tool.Model.get_ramp_frame_from_points(self.bottom, top)
        if run < 1e-6:
            self.report({"WARNING"}, "The top must be away from the bottom in plan.")
            return
        props = tool.Model.get_model_props()
        if props.ramp_max_slope and abs(rise / run * 100) > props.ramp_max_slope:
            self.report(
                {"WARNING"}, f"Slope {tool.Model.format_ramp_slope(run, rise)} exceeds {props.ramp_max_slope:g} %"
            )

        ifc_file = tool.Ifc.get()
        ifc_class = ifcopenshell.util.type.get_applicable_entities(self.relating_type.is_a(), ifc_file.schema)[0]
        ifc_class = ifc_class.ifc_class
        obj = bpy.data.objects.new(
            tool.Model.generate_occurrence_name(self.relating_type, ifc_class), bpy.data.meshes.new("Dummy")
        )
        obj.matrix_world = frame
        bpy.context.view_layer.update()
        element = bonsai.core.root.assign_class(
            tool.Ifc, tool.Collector, tool.Root, obj=obj, ifc_class=ifc_class, should_add_representation=False
        )
        ifcopenshell.api.type.assign_type(ifc_file, related_objects=[element], relating_type=self.relating_type)
        data = {"run": run, "rise": rise, "width": props.ramp_width, "alignment": props.ramp_alignment}
        make_parametric_ramp(obj, data)
        tool.Blender.select_and_activate_single_object(context, obj)
        fmt = tool.Polyline.format_input_ui_units
        self.report(
            {"INFO"},
            f"Ramp flight: run {fmt(run)}, rise {fmt(rise)}, slope {tool.Model.format_ramp_slope(run, rise)}",
        )

    def modal(self, context, event):
        return IfcStore.execute_ifc_operator(self, context, event, method="MODAL")

    def _modal(self, context, event):
        if not self.relating_type or not self.relating_type.is_a("IfcRampFlightType"):
            self.report({"WARNING"}, "You need to select a ramp flight type.")
            self.cleanup(context)
            return {"FINISHED"}

        PolylineDecorator.update(event, self.tool_state, self.input_ui, self.snapping_points[0])
        tool.Blender.update_viewport()

        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            self.handle_mouse_move(context, event)
            return {"PASS_THROUGH"}

        self.handle_instructions(context, {}, self.get_readout())
        self.handle_mouse_move(context, event, should_round=True)
        self.choose_axis(event)
        self.handle_snap_selection(context, event)

        is_click = not self.tool_state.is_input_on and event.value == "RELEASE" and event.type == "LEFTMOUSE"
        is_typed = (
            self.tool_state.is_input_on
            and event.value == "RELEASE"
            and event.type in {"RET", "NUMPAD_ENTER"}
            and self.bottom is not None
        )
        if is_typed and self.recalculate_inputs(context) is False:
            return {"RUNNING_MODAL"}
        if is_click or is_typed:
            if self.bottom is None:
                self.bottom = self.get_snapped_point()
                tool.Polyline.insert_polyline_point(self.input_ui, self.tool_state)
            else:
                self.create_ramp(context, self.get_top())
                self.cleanup(context)
                return {"FINISHED"}
            tool.Blender.update_viewport()
            return {"RUNNING_MODAL"}

        self.handle_keyboard_input(context, event)
        if event.value == "RELEASE" and event.type in {"R", "S"} and self.bottom is not None:
            self.recalculate_inputs(context)
            self.tool_state.mode = "Edit"
            self.tool_state.is_input_on = True
            self.input_type = self.tool_state.input_type = "RISE" if event.type == "R" else "SLOPE"
            # Start a fresh number: what was typed for the run must not carry over.
            self.number_input = []
            self.number_output = ""
            self.is_typing = False
            self.input_ui.set_value(self.input_type, "")
            PolylineDecorator.update(event, self.tool_state, self.input_ui, self.snapping_points[0])
            tool.Blender.update_viewport()

        cancel = self.handle_cancelation(context, event)
        if cancel is not None:
            return cancel

        return {"RUNNING_MODAL"}

    def invoke(self, context, event):
        return IfcStore.execute_ifc_operator(self, context, event, method="INVOKE")

    def _invoke(self, context, event):
        super().invoke(context, event)
        ProductDecorator.install(context)
        self.tool_state.use_default_container = True
        self.set_initial_plane_method(context, event, "XY")
        return {"RUNNING_MODAL"}
