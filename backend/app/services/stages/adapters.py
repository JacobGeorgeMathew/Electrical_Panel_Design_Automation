"""Trusted stage bindings shared by the scheduler and bounded workers."""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable

from app.models.document import DirtyStage
from app.services.stages import artifacts as a, electrical as e, physical as p
from app.services.stages.contracts import FrozenContract


@dataclass(frozen=True)
class Adapter:
    stage_id: DirtyStage
    inputs: type[FrozenContract]
    outputs: type[FrozenContract]
    execute: Callable


# Placement has four serial boundaries. Keeping their names/types in signatures
# prevents an enclosure candidate from masquerading as a completed placement.
ADAPTERS = MappingProxyType({
    'requirements': Adapter('requirements', e.RequirementsInput, e.RequirementsOutput, e.requirements_stage),
    'calculations': Adapter('calculations', e.CalculationsInput, e.CalculationsOutput, e.calculations_stage),
    'selection': Adapter('selection', e.SelectionInput, e.SelectionOutput, e.selection_stage),
    'connectivity': Adapter('connectivity', e.ConnectivityInput, e.ConnectivityOutput, e.connectivity_stage),
    'schematic': Adapter('schematic', e.SchematicInput, e.SchematicOutput, e.schematic_stage),
    'enclosure': Adapter('placement', p.EnclosureInput, p.EnclosureOutput, p.enclosure_stage),
    'zoning': Adapter('placement', p.ZoningInput, p.ZoningOutput, p.zoning_stage),
    'placement': Adapter('placement', p.PlacementInput, p.PlacementOutput, p.placement_stage),
    'ducts': Adapter('placement', p.DuctsInput, p.PhysicalOutput, p.ducts_stage),
    'routes': Adapter('routes', p.RoutesInput, p.PhysicalOutput, p.routes_stage),
    'local_geometry': Adapter('physical_validation', p.GeometryInput, p.PhysicalOutput, p.local_geometry_stage),
    'physical_validation': Adapter('physical_validation', p.PhysicalValidationInput, p.PhysicalOutput,
                                   p.physical_validation_stage),
    'bom': Adapter('bom', a.BOMInput, a.BOMOutput, a.bom_stage),
    'cad': Adapter('cad', a.CADInput, a.CADOutput, a.cad_stage),
})
