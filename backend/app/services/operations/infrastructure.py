"""Bounded infrastructure edits; no routing or publication during Apply/Save."""
from app.geometry.transforms import component_bounds
from app.models.document import GenerationIntent
from app.models.pdm import Position3D, ValidationViolation
from app.services.operations.physical import physical_target, validate_placement, reject


def set_placement_lock(candidate, op, choices=None):
    component=physical_target(candidate,op)
    locked=op.parameters.locked
    intent=candidate.document.generation_intent or GenerationIntent()
    before=component.placement_locked
    member=component.cem_component_id in intent.locked_placements
    if before==locked and member==locked:return []
    component.placement_locked=locked
    if locked and not member:intent.locked_placements.append(component.cem_component_id)
    if not locked and member:intent.locked_placements.remove(component.cem_component_id)
    candidate.document.generation_intent=intent
    return ['placement_lock']


def modify_infrastructure(candidate, op, choices=None):
    original=candidate.snapshots.pdm
    pdm=original.model_copy(deep=True)
    rail_edit=op.type=='ModifyDINRail'
    collection=pdm.rails if rail_edit else pdm.ducts
    item=next((i for i in collection if i.id==op.target.id),None)
    if item is None:reject(op,'OPERATION_TARGET','Infrastructure target is absent.')
    if item.orientation not in (('HORIZONTAL',) if rail_edit else ('HORIZONTAL','VERTICAL')):
        reject(op,'OPERATION_GEOMETRY','Unsupported infrastructure orientation.')
    old=item.model_copy(deep=True)
    position=op.parameters.position_mm
    for k in ('x','y','z'):setattr(item,k,getattr(position,k))
    if rail_edit:item.length=op.parameters.length_mm
    elif item.orientation=='HORIZONTAL':item.width=op.parameters.length_mm
    else:item.height=op.parameters.length_mm
    relocations={r.target.pdm_component_id:r for r in op.parameters.relocations}
    if len(relocations)!=len(op.parameters.relocations):reject(op,'OPERATION_TARGET','Duplicate dependent relocation.')
    for component in pdm.components:
        relocation=relocations.get(component.id)
        if relocation:
            if relocation.target.cem_component_id!=component.cem_component_id:
                reject(op,'OPERATION_TARGET','Relocation identities differ.')
            if component.placement_locked and component.position.model_dump()!=relocation.position_mm.model_dump():
                reject(op,'PLACEMENT_LOCKED','Unlock the component explicitly before relocation.')
            component.position=Position3D(**relocation.position_mm.model_dump())
        if rail_edit and component.rail_id==item.id:
            lo,hi=component_bounds(component)
            # Unknown nominal datums are not inferred as reviewed mounting data.
            # Preserve their prior mounting relationship by explicit translation.
            prior=next(c for c in original.components if c.id==component.id)
            moved=any(getattr(old,k)!=getattr(item,k) for k in ('x','y','z'))
            if moved and relocation is None:
                reject(op,'MOUNTING_DEPENDENCIES','Rail movement requires explicit dependent-component relocations.')
            if (lo[0]<item.x-1e-6 or hi[0]>item.x+item.length+1e-6):
                reject(op,'MOUNTING_DEPENDENCIES','Relocate dependent devices inside the edited rail length.')
            if moved and component.mounting_constraint is None and any(abs(
                getattr(component.position,k)-getattr(prior.position,k)-getattr(item,k)+getattr(old,k))>1e-6 for k in ('x','y','z')):
                reject(op,'MOUNTING_DEPENDENCIES','Nominal mounting must preserve its existing support offset.')
    if set(relocations)-{c.id for c in pdm.components}:reject(op,'OPERATION_TARGET','Unknown dependent relocation.')
    if rail_edit:
        x1=pdm.mounting_plate_x+(pdm.mounting_plate_width or pdm.enclosure_width-2*pdm.mounting_plate_x)
        y1=pdm.mounting_plate_y+(pdm.mounting_plate_height or pdm.enclosure_height-2*pdm.mounting_plate_y)
        if (item.x<pdm.mounting_plate_x or item.x+item.length>min(x1,pdm.enclosure_width)
                or item.y<pdm.mounting_plate_y or item.y+item.profile_height>min(y1,pdm.enclosure_height)
                or item.z<pdm.mounting_plate_z or item.z+item.profile_depth>pdm.enclosure_depth):
            reject(op,'OPERATION_PHYSICAL_CONSTRAINT','DIN rail leaves the plate or enclosure.')
        for accessory in pdm.accessories:
            if accessory.parent_id==item.id:
                dependents=[c for c in pdm.components if c.rail_id==item.id]
                if any(any(abs(getattr(c.position,k)-getattr(next(p for p in original.components if p.id==c.id).position,k)
                    -getattr(item,k)+getattr(old,k))>1e-6 for k in ('x','y','z')) for c in dependents):
                    reject(op,'MOUNTING_DEPENDENCIES','Relocating devices relative to dependent mounting hardware requires a separate supported hardware operation.')
                for k in ('x','y','z'):
                    setattr(accessory.position,k,getattr(accessory.position,k)+getattr(item,k)-getattr(old,k))
                if accessory.position.x<item.x or accessory.position.x+accessory.width>item.x+item.length:
                    reject(op,'MOUNTING_DEPENDENCIES','Edited rail cannot leave dependent mounting hardware unsupported.')
    validate_placement(pdm,op,candidate.snapshots.cem)
    if pdm==original:return []
    # Preserve stale routes for draft/history inspection. Dirty stages fence
    # publication; explicit Recompute replaces the entire connected network.
    pdm.validation_results=[ValidationViolation(type='ROUTING',severity='CRITICAL',object_a=item.id,
        required_value=1,actual_value=0,unit='recompute',message='Infrastructure changed; connected-network routing is unresolved.')]
    candidate.snapshots.pdm=pdm
    return ['infrastructure']
