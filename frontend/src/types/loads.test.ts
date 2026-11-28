import {expect, it} from 'vitest';
import fixture from './fixtures/load-schedule-v1.json';
import type {LoadSchedule} from './loads';
import {newFeeder, newLoadSchedule} from './loads';

it('retains IDs, units, evidence and states through JSON and edits',()=>{
  const value = fixture as LoadSchedule;
  const copy: LoadSchedule = JSON.parse(JSON.stringify(value));
  copy.feeders[0].name = 'Renamed';
  expect(copy.feeders[0].id).toBe(value.feeders[0].id);
  expect(copy.feeders[0].loads).toEqual(value.feeders[0].loads);
  expect(copy.evidence).toEqual(value.evidence);
  expect(copy.feeders[0].loads[0].connected_current.unit).toBe('A');
});

it('allocates identities once without inventing engineering inputs',()=>{
  const schedule = newLoadSchedule();
  schedule.feeders.push(newFeeder(),newFeeder());
  expect(new Set(schedule.feeders.map(f=>f.id)).size).toBe(2);
  expect(schedule.feeders[0].loads[0].connected_current.value).toBeNull();
  expect(schedule.feeders[0].phase_assignment.state).toBe('MISSING');
  expect(schedule.environment.ambient_temperature.value).toBeNull();
});
