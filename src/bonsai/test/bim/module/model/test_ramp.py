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

"""Parametric ramp flights: the measurable case of IfcOpenShell #10475 (two
points (0, 0, 0) and (6, 0, 0.5), width 1.5 m) and the edit lifecycle."""

import json

import bpy
import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.type
import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.shape
import ifcopenshell.util.unit
import numpy as np
import pytest
from mathutils import Vector

import bonsai.core.root
import bonsai.tool as tool
from bonsai.bim.module.model.ramp import make_parametric_ramp
from test.bim.bootstrap import NewFile

pytestmark = pytest.mark.model


def _ramp_flight(thickness: float = 0.2):
    """A ramp flight of a layered type, with an object at the origin."""
    bpy.ops.bim.create_project()
    ifc_file = tool.Ifc.get()
    flight_type = ifcopenshell.api.root.create_entity(ifc_file, ifc_class="IfcRampFlightType", name="RF-200")
    layer_set = ifcopenshell.api.material.add_material_set(ifc_file, name="RF-200", set_type="IfcMaterialLayerSet")
    concrete = ifcopenshell.api.material.add_material(ifc_file, name="Concrete")
    layer = ifcopenshell.api.material.add_layer(ifc_file, layer_set=layer_set, material=concrete)
    layer.LayerThickness = thickness
    ifcopenshell.api.material.assign_material(ifc_file, products=[flight_type], material=layer_set)
    obj = bpy.data.objects.new("RampFlight", bpy.data.meshes.new("Dummy"))
    element = bonsai.core.root.assign_class(
        tool.Ifc, tool.Collector, tool.Root, obj=obj, ifc_class="IfcRampFlight", should_add_representation=False
    )
    ifcopenshell.api.type.assign_type(ifc_file, related_objects=[element], relating_type=flight_type)
    tool.Blender.select_and_activate_single_object(bpy.context, obj)
    return obj, element


def _top_surface_z(element) -> tuple[float, float]:
    """World z of the lowest and highest vertex of the body's top face."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, element)
    verts = np.array(ifcopenshell.util.shape.get_vertices(shape.geometry))
    return verts[:, 2].min(), verts[:, 2].max()


class TestMakeParametricRamp(NewFile):
    def test_the_issue_example(self):
        obj, element = _ramp_flight()
        frame, run, rise = tool.Model.get_ramp_frame_from_points(Vector((0, 0, 0)), Vector((6, 0, 0.5)))
        obj.matrix_world = frame
        make_parametric_ramp(obj, {"run": run, "rise": rise, "width": 1.5, "alignment": "CENTER"})

        data = json.loads(ifcopenshell.util.element.get_pset(element, "BBIM_Ramp", "Data"))
        assert data == {"run": 6.0, "rise": 0.5, "width": 1.5, "alignment": "CENTER"}

        # The top surface runs from z = 0 at the bottom to z = 0.5 at the top.
        matrix = ifcopenshell.util.placement.get_placement(element.ObjectPlacement, should_return_si=True)
        length = tool.Model.get_ramp_slope(6.0, 0.5)["sloped_length"]
        assert np.allclose((matrix @ np.array([0, 0, 0, 1]))[:3], (0, 0, 0), atol=1e-6)
        assert np.allclose((matrix @ np.array([length, 0, 0, 1]))[:3], (6, 0, 0.5), atol=1e-6)
        low, high = _top_surface_z(element)
        assert high == pytest.approx(0.5, abs=1e-4)
        assert low < 0  # the layers hang below the top surface

        usage = ifcopenshell.util.element.get_material(element, should_skip_usage=False)
        assert usage.LayerSetDirection == "AXIS3"
        assert usage.DirectionSense == "NEGATIVE"
        common = ifcopenshell.util.element.get_pset(element, "Pset_RampFlightCommon")
        assert common["ClearWidth"] == pytest.approx(1.5)
        angle_scale = ifcopenshell.util.unit.calculate_unit_scale(tool.Ifc.get(), "PLANEANGLEUNIT")
        assert np.degrees(common["Slope"] * angle_scale) == pytest.approx(4.7636, abs=1e-3)

    def test_editing_the_rise_keeps_the_bottom_and_direction(self):
        obj, element = _ramp_flight()
        frame, run, rise = tool.Model.get_ramp_frame_from_points(Vector((1, 2, 0)), Vector((1, 8, 0.5)))
        obj.matrix_world = frame
        make_parametric_ramp(obj, {"run": run, "rise": rise, "width": 1.2, "alignment": "LEFT"})

        bpy.ops.bim.enable_editing_ramp()
        props = tool.Model.get_ramp_props(obj)
        assert props.is_editing and props.alignment == "LEFT"
        props.rise = 0.3
        bpy.ops.bim.finish_editing_ramp()

        assert not props.is_editing
        data = json.loads(ifcopenshell.util.element.get_pset(element, "BBIM_Ramp", "Data"))
        assert data["rise"] == pytest.approx(0.3)
        matrix = ifcopenshell.util.placement.get_placement(element.ObjectPlacement, should_return_si=True)
        length = tool.Model.get_ramp_slope(6.0, 0.3)["sloped_length"]
        assert np.allclose((matrix @ np.array([0, 0, 0, 1]))[:3], (1, 2, 0), atol=1e-6)
        assert np.allclose((matrix @ np.array([length, 0, 0, 1]))[:3], (1, 8, 0.3), atol=1e-6)

    def test_cancelling_an_edit_restores_the_flight(self):
        obj, element = _ramp_flight()
        make_parametric_ramp(obj, {"run": 6.0, "rise": 0.5, "width": 1.5, "alignment": "CENTER"})
        bpy.ops.bim.enable_editing_ramp()
        tool.Model.get_ramp_props(obj).run = 9.0
        bpy.ops.bim.cancel_editing_ramp()
        data = json.loads(ifcopenshell.util.element.get_pset(element, "BBIM_Ramp", "Data"))
        assert data["run"] == pytest.approx(6.0)
        assert tool.Model.get_ramp_props(obj).run == pytest.approx(6.0)

    def test_changing_the_type_layers_keeps_the_slope(self):
        obj, element = _ramp_flight()
        make_parametric_ramp(obj, {"run": 6.0, "rise": 0.5, "width": 1.5, "alignment": "CENTER"})
        layer_set = ifcopenshell.util.element.get_material(element, should_skip_usage=True)
        layer_set.MaterialLayers[0].LayerThickness = 0.3
        from bonsai.bim.module.model.slab import DumbSlabPlaner

        DumbSlabPlaner().regenerate_from_layer_set(layer_set)
        low, high = _top_surface_z(element)
        assert high == pytest.approx(0.5, abs=1e-4)
        # 0.3 m measured square to the slope: its lowest corner is at the bottom of the flight.
        cos_slope = 6.0 / tool.Model.get_ramp_slope(6.0, 0.5)["sloped_length"]
        assert low == pytest.approx(-0.3 * cos_slope, abs=1e-4)
