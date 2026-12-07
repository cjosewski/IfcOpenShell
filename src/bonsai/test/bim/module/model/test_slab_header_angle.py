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

"""Selecting a slab reads its slope into the Slab tool's angle. A slab whose
layers hang below its reference plane is extruded downwards; that must read
as level, not 180 degrees, or the next slab drawn is mirrored."""

import math

import bpy
import ifcopenshell.api.geometry
import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.type
import ifcopenshell.util.representation
import pytest

import bonsai.core.root
import bonsai.tool as tool
from bonsai.bim.handler import _read_headers_into_props
from bonsai.bim.module.model.data import AuthoringData
from test.bim.bootstrap import NewFile

pytestmark = pytest.mark.model


def _slab(direction_sense: str, x_angle: float = 0.0):
    bpy.ops.bim.create_project()
    ifc_file = tool.Ifc.get()
    slab_type = ifcopenshell.api.root.create_entity(ifc_file, ifc_class="IfcSlabType", name="SL-200")
    layer_set = ifcopenshell.api.material.add_material_set(ifc_file, name="SL-200", set_type="IfcMaterialLayerSet")
    layer = ifcopenshell.api.material.add_layer(
        ifc_file, layer_set=layer_set, material=ifcopenshell.api.material.add_material(ifc_file, name="Concrete")
    )
    layer.LayerThickness = 0.2
    ifcopenshell.api.material.assign_material(ifc_file, products=[slab_type], material=layer_set)
    obj = bpy.data.objects.new("Slab", bpy.data.meshes.new("Dummy"))
    element = bonsai.core.root.assign_class(
        tool.Ifc, tool.Collector, tool.Root, obj=obj, ifc_class="IfcSlab", should_add_representation=False
    )
    ifcopenshell.api.type.assign_type(ifc_file, related_objects=[element], relating_type=slab_type)
    body = ifcopenshell.util.representation.get_context(ifc_file, "Model", "Body", "MODEL_VIEW")
    representation = ifcopenshell.api.geometry.add_slab_representation(
        ifc_file,
        context=body,
        depth=0.2,
        direction_sense=direction_sense,
        x_angle=x_angle,
        polyline=[(0, 0), (4, 0), (4, 3), (0, 3), (0, 0)],
    )
    ifcopenshell.api.geometry.assign_representation(ifc_file, product=element, representation=representation)
    tool.Blender.select_and_activate_single_object(bpy.context, obj)
    AuthoringData.load()
    return obj, element


class TestSlabHeaderAngle(NewFile):
    @pytest.mark.parametrize("direction_sense", ["POSITIVE", "NEGATIVE"])
    def test_a_level_slab_reads_as_level(self, direction_sense):
        obj, element = _slab(direction_sense)
        _read_headers_into_props(obj, element)
        assert tool.Model.get_model_props().x_angle == pytest.approx(0.0, abs=1e-6)

    @pytest.mark.parametrize("direction_sense", ["POSITIVE", "NEGATIVE"])
    def test_a_sloped_slab_reads_its_slope(self, direction_sense):
        obj, element = _slab(direction_sense, x_angle=math.radians(10))
        _read_headers_into_props(obj, element)
        assert abs(tool.Model.get_model_props().x_angle) == pytest.approx(math.radians(10), abs=1e-6)
