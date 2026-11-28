from app.algorithms.cp_sat_placement import CPSATPlacementOptimizer
from app.models.document import snapshot_sha256
from app.services.operations.physical import reject


def optimize_placement(candidate,op,choices):
    pdm=candidate.snapshots.pdm
    if op.target.id!=pdm.id:reject(op,'OPERATION_TARGET','Optimization target must be the working physical model.')
    row=choices.components.get(op.parameters.enclosure_component_version_id)
    if (not row or row.get('code')!=pdm.enclosure_id or row.get('category')!='ENCLOSURE'
            or row.get('specification',{}).get('import_source')!='reviewed-catalog-v1'
            or any(row.get(k)!=getattr(pdm,'enclosure_'+k) for k in ('width','height','depth'))):
        reject(op,'OPTIMIZATION_UNRESOLVED','An exact matching reviewed enclosure catalog version is required.')
    spec=row['specification']
    frame=dict(mounting_plate_offset_x=pdm.mounting_plate_x,mounting_plate_offset_y=pdm.mounting_plate_y,
        mounting_plate_offset_z=pdm.mounting_plate_z,
        mounting_plate_width=pdm.mounting_plate_width or pdm.enclosure_width-2*pdm.mounting_plate_x,
        mounting_plate_height=pdm.mounting_plate_height or pdm.enclosure_height-2*pdm.mounting_plate_y)
    if any(spec.get(k)!=v for k,v in frame.items()):
        reject(op,'OPTIMIZATION_UNRESOLVED','Reviewed enclosure plate frame differs from the working cabinet.')
    for component in candidate.snapshots.cem.components:
        source=choices.components.get(component.component_version_id)
        if (component.engineering_contract is None or not source
                or source.get('engineering_contract')!=component.engineering_contract.model_dump(mode='json')
                or any(source.get(k)!=getattr(component,k) for k in ('width','height','depth'))):
            reject(op,'OPTIMIZATION_UNRESOLVED','Device geometry and mounting evidence must match the exact server-owned catalog version.')
    locks=candidate.document.generation_intent.locked_placements if candidate.document.generation_intent else []
    result=CPSATPlacementOptimizer().solve_existing(pdm,candidate.snapshots.cem,locks)
    if not result.feasible:reject(op,'PLACEMENT_'+result.status,result.message)
    replacement=pdm.model_copy(deep=True);replacement.components=result.components
    if op.parameters.candidate_sha256 is not None and snapshot_sha256(replacement)!=op.parameters.candidate_sha256:
        reject(op,'OPTIMIZATION_PREVIEW_CHANGED','Optimization differs from the reviewed preview; preview again.')
    if replacement==pdm:return []
    candidate.snapshots.pdm=replacement
    return ['optimization']
