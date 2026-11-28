import {expect, it} from 'vitest';
import fixture from './fixtures/db-screening-v1.json';
import type {DBEngineeringPreviewRequest, EngineeringMethodRequest} from './engineering';
import loadFixture from './fixtures/load-schedule-v1.json';
import type {LoadSchedule} from './loads';

it('retains the shared method version, explicit units and pending review disposition',()=>{
  const method = fixture.request as EngineeringMethodRequest;
  const request: DBEngineeringPreviewRequest = {
    load_schedule: loadFixture as LoadSchedule, phases: 3, scenario_id: 'fixture-scenario',
    calculations: [{subject_id:'fixture-conductor',request:method}],
  };
  const copy: DBEngineeringPreviewRequest = JSON.parse(JSON.stringify(request));
  expect(copy.calculations?.[0].request.method_version).toBe('0.2.0');
  expect(copy.calculations?.[0].request.quantities?.find(q=>q.key==='route_length_mm')?.unit).toBe('mm');
  expect(copy.load_schedule.feeders[0].id).toBe(loadFixture.feeders[0].id);
  expect(fixture.expected.review_status).toBe('PENDING_QUALIFIED_REVIEW');
});
