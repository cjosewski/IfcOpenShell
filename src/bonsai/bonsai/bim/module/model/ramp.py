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
import ifcopenshell.util.element
import ifcopenshell.util.representation
import ifcopenshell.util.unit
from mathutils import Vector

import bonsai.core.geometry
import bonsai.tool as tool
from bonsai.bim.module.drawing import gizmos as gizmo
from bonsai.bim.module.drawing.gizmos import DimensionGizmoConfig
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
