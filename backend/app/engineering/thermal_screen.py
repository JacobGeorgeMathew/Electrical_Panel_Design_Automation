"""M08 input/loss screening, with no approved temperature estimator enabled.

D03 has no approved applicability, coefficients or numerical reference tolerances.
Exact catalog loss accounting is arithmetic only. It cannot establish an internal
temperature, temperature rise, hotspot limit or assembly compliance.
"""
from hashlib import sha256
import json
import math
from typing import Literal

from pydantic import Field

from app.engineering.rules import RegistryRecord
from app.engineering.screening_contracts import ScreenIssue
from app.models.catalog_engineering import EngineeringCatalogContract
from app.models.identity import StableID, unique_ids
from app.models.loads import CurrentInput, LoadSchedule, TemperatureInput

THERMAL_SCREEN_VERSION = 'db-thermal-screen/1'


class ThermalDeviceInput(RegistryRecord):
    component_id: StableID
    catalog_id: StableID
    component_version_id: StableID | None = None
    quantity: int = Field(default=1, gt=0, strict=True)
    loaded_poles: int | None = Field(default=None, gt=0, strict=True)
    current: CurrentInput = Field(default_factory=CurrentInput)
    # Exact product operating/test configuration, never inferred from its name.
    conditions: StableID | None = None
    engineering: EngineeringCatalogContract | None = None


class ThermalEnclosureInput(RegistryRecord):
    enclosure_id: StableID
    width_mm: float | None = Field(default=None, gt=0, strict=True)
    height_mm: float | None = Field(default=None, gt=0, strict=True)
    depth_mm: float | None = Field(default=None, gt=0, strict=True)
    configuration_id: StableID | None = None
    # Descriptive inputs only: no ventilation/adjacency correction is enabled.
    installation: StableID | None = None
    ventilation: StableID | None = None
    evidence_ids: tuple[StableID, ...] = ()


class ThermalScreenRequest(RegistryRecord):
    archetype: StableID = 'DB'
    ambient: TemperatureInput = Field(default_factory=TemperatureInput)
    enclosure: ThermalEnclosureInput
    devices: tuple[ThermalDeviceInput, ...] = ()


class ThermalLossEntry(RegistryRecord):
    component_id: StableID
    catalog_id: StableID
    component_version_id: StableID
    basis: Literal['PER_POLE', 'DEVICE']
    current_a: float
    ambient_degc: float
    conditions: StableID
    multiplier: int
    loss_w: float
    evidence_ids: tuple[StableID, ...]


class ThermalScreen(RegistryRecord):
    schema_version: Literal['db-thermal-screen/1'] = THERMAL_SCREEN_VERSION
    method_id: Literal['M08'] = 'M08'
    status: Literal['UNRESOLVED'] = 'UNRESOLVED'
    review_status: Literal['PENDING_QUALIFIED_REVIEW'] = 'PENDING_QUALIFIED_REVIEW'
    input_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    # Partial subtotal is never a complete cabinet loss budget.
    catalog_loss_subtotal_w: float | None = None
    loss_entries: tuple[ThermalLossEntry, ...] = ()
    estimated_internal_temperature_degc: None = None
    estimated_rise_k: None = None
    unresolved: tuple[ScreenIssue, ...] = Field(min_length=1)
    assumptions: tuple[str, ...] = (
        'Only exact reviewed catalog current, ambient and configuration matches enter the loss subtotal.',
        'No current-squared scaling, interpolation, default heat coefficient or inferred exposed area is used.',
        'W/L is a prototype enclosure-selection constraint, not a temperature estimate.',
        'Simple screening does not validate temperature rise, hotspots or standards compliance.',
    )


def screen_thermal(request: ThermalScreenRequest) -> ThermalScreen:
    """Deterministic, read-only capability assessment; requests cannot grant approval."""
    request = ThermalScreenRequest.model_validate(request.model_dump(mode='python'))
    unique_ids((d.component_id for d in request.devices), 'thermal.devices')
    issues, entries = [], []

    def issue(code, reference, message):
        issues.append(ScreenIssue(code=code, reference_id=reference, message=message))

    issue('METHOD_NOT_APPROVED', 'D03',
          'M08 applicability, enclosure heat-transfer data and independent reference tolerances await qualified review.')
    issue('LOSS_BUDGET_INCOMPLETE', request.enclosure.enclosure_id,
          'Device subtotal excludes unaccounted conductor/contact losses and assembly overlap; a complete reconciled loss ledger is required.')
    if request.archetype != 'DB':
        issue('UNSUPPORTED_ARCHETYPE', request.archetype, 'Only prototype DB input screening is supported.')
    if request.ambient.value is None:
        issue('MISSING_AMBIENT', 'ambient', 'External design ambient in degC with evidence is missing.')
    elif request.ambient.state != 'CONFIRMED':
        issue('UNCONFIRMED_AMBIENT', 'ambient', 'Ambient is assumed or derived; its applicability requires review.')
    enc = request.enclosure
    for field in ('width_mm', 'height_mm', 'depth_mm', 'configuration_id', 'installation', 'ventilation'):
        if getattr(enc, field) is None:
            issue('MISSING_ENCLOSURE_DATA', field, f'Enclosure {field} is missing; no default is used.')
    if not enc.evidence_ids:
        issue('MISSING_ENCLOSURE_EVIDENCE', enc.enclosure_id,
              'Enclosure configuration, exposure and dissipation conditions have no source evidence.')
    issue('HEAT_TRANSFER_UNAVAILABLE', enc.enclosure_id,
          'No approved effective exposed area, heat-transfer coefficient or tested dissipation curve is available for this configuration.')
    issue('TEMPERATURE_LIMITS_UNAVAILABLE', enc.enclosure_id,
          'Reviewed internal temperature limits for the installed devices and enclosure are unavailable.')
    if not request.devices:
        issue('MISSING_DEVICE_INVENTORY', enc.enclosure_id, 'No complete device/load inventory is supplied.')

    for device in sorted(request.devices, key=lambda d: d.component_id):
        ref = device.component_id
        blocked = False
        for missing, code, message in (
            (device.component_version_id is None, 'MISSING_CATALOG_PIN', 'Exact catalog component version is missing.'),
            (device.current.value is None, 'MISSING_LOAD', 'Actual component current in A with evidence is missing; rated current is not substituted.'),
            (device.conditions is None, 'MISSING_LOSS_CONDITIONS', 'Exact loss-rating operating configuration is missing.'),
        ):
            if missing:
                issue(code, ref, message)
                blocked = True
        if device.current.value is not None and device.current.state != 'CONFIRMED':
            issue('UNCONFIRMED_LOAD', ref, 'Actual current is assumed or derived; no reviewed load mapping is available.')
            blocked = True
        contract = device.engineering
        if contract is None or contract.heat_loss.state != 'REVIEWED':
            issue('MISSING_REVIEWED_HEAT_LOSS', ref,
                  'Reviewed catalog heat loss, basis, reference current, ambient and conditions are required; nominal heat_loss is not evidence.')
            continue
        if blocked or request.ambient.value is None or request.ambient.state != 'CONFIRMED':
            continue
        matches = [r for r in contract.heat_loss.value
                   if r.reference_current.value == device.current.value
                   and r.ambient_temperature.value == request.ambient.value
                   and r.conditions == device.conditions]
        if len(matches) != 1:
            issue('UNSUPPORTED_LOSS_POINT', ref,
                  'A unique exact current/ambient/configuration loss point is required; no scaling or extrapolation is enabled.')
            continue
        rating = matches[0]
        if rating.basis == 'ASSEMBLY' or (rating.basis == 'PER_POLE' and device.loaded_poles is None):
            issue('UNSUPPORTED_LOSS_BASIS', ref,
                  'Assembly coverage needs a reconciled ledger; per-pole losses need an explicit loaded-pole count.')
            continue
        multiplier = device.quantity * (device.loaded_poles if rating.basis == 'PER_POLE' else 1)
        try:
            loss = rating.loss.value * multiplier
        except OverflowError:
            issue('NONFINITE_LOSS', ref, 'Catalog loss multiplier exceeds the finite numeric domain.')
            continue
        if not math.isfinite(loss):
            issue('NONFINITE_LOSS', ref, 'Catalog loss arithmetic exceeds the finite numeric domain.')
            continue
        entries.append(ThermalLossEntry(component_id=ref, catalog_id=device.catalog_id,
            component_version_id=device.component_version_id, basis=rating.basis,
            current_a=device.current.value, ambient_degc=request.ambient.value,
            conditions=device.conditions, multiplier=multiplier, loss_w=loss,
            evidence_ids=tuple(sorted(contract.heat_loss.evidence_ids))))
    subtotal = sum(entry.loss_w for entry in entries) if entries else None
    if subtotal is not None and not math.isfinite(subtotal):
        issue('NONFINITE_LOSS', enc.enclosure_id, 'Catalog subtotal exceeds the finite numeric domain.')
        subtotal = None
    payload = request.model_dump(mode='json')
    payload['devices'] = sorted(payload['devices'], key=lambda d: d['component_id'])
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return ThermalScreen(input_sha256=digest, catalog_loss_subtotal_w=subtotal,
                         loss_entries=tuple(entries), unresolved=tuple(issues))


def screen_saved_thermal(cem, pdm) -> ThermalScreen:
    """Project saved intent without inventing per-device loads or installation data.

    Saved CEM has no reviewed mapping of its load schedule to component operating
    currents/conditions. The legacy scalar losses remain solely in the W/L screen.
    """
    schedules = [item for item in cem.requirements if item.id == 'load_schedule']
    ambient = LoadSchedule.model_validate(schedules[0].value).environment.ambient_temperature if len(schedules) == 1 else TemperatureInput()
    return screen_thermal(ThermalScreenRequest(archetype=cem.panel_type, ambient=ambient,
        enclosure=ThermalEnclosureInput(enclosure_id=pdm.enclosure_id,
            width_mm=pdm.enclosure_width if pdm.enclosure_width > 0 else None,
            height_mm=pdm.enclosure_height if pdm.enclosure_height > 0 else None,
            depth_mm=pdm.enclosure_depth if pdm.enclosure_depth > 0 else None),
        devices=tuple(ThermalDeviceInput(component_id=c.id, catalog_id=c.catalog_id,
            component_version_id=c.component_version_id, quantity=c.quantity,
            engineering=c.engineering_contract) for c in cem.components)))
