import {expect, it} from 'vitest';
import fixture from './fixtures/catalog-engineering-v1.json';
import type {EngineeringCatalogContract, CatalogValue, TerminalPosition} from './catalogEngineering';

it('round trips shared unverified catalog evidence without changing IDs or units', () => {
  const contract = fixture as EngineeringCatalogContract;
  const copy: EngineeringCatalogContract = JSON.parse(JSON.stringify(contract));
  expect(copy).toEqual(contract);
  expect(copy.terminals?.[0].id).toBe('T-IN');
  expect(copy.conductor?.cross_section.value?.unit).toBe('mm2');
  expect(copy.terminals?.[0].position.value?.datum).toBe('COMPONENT_LOCAL_ORIGIN');
  expect(copy.heat_loss.value?.[0].loss).toEqual({value: 0, unit: 'W'});
  expect(copy.evidence[0].review).toBeNull();
});

it('keeps missing positions distinct from a measured zero coordinate', () => {
  const missing: CatalogValue<TerminalPosition> = {state: 'MISSING', value: null, evidence_ids: []};
  const zero: CatalogValue<TerminalPosition> = {
    state: 'UNVERIFIED', value: {x: 0, y: 0, z: 0, unit: 'mm', datum: 'COMPONENT_LOCAL_ORIGIN'}, evidence_ids: ['source'],
  };
  expect(missing.value).toBeNull();
  expect(zero.value?.x).toBe(0);
  // @ts-expect-error Area units cannot replace position length units.
  const invalid: TerminalPosition = {x: 0, y: 0, z: 0, unit: 'mm2', datum: 'COMPONENT_LOCAL_ORIGIN'};
  expect(invalid.unit).toBe('mm2');
});
