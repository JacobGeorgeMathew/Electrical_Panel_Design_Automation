"""Frozen bounded evaluation planning, scoring and opt-in reviewed live execution.

This is evaluation tooling, not an application workflow or approval mechanism.
Run from backend/ with its own interpreter. --plan makes no network requests.
Live execution requires a separate human review record bound to the exact plan.
"""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sqlite3
from time import monotonic
from uuid import uuid4

from app.ai.contracts import AssistantUnavailable, ProviderLimits
from app.ai.openrouter import (ADAPTER_VERSION, MODEL, MODEL_VERSION, DecisionRequest,
    OpenRouterPilotAuthorization, decision_payload)
from app.ai.openrouter_smoke import load_private_settings
from app.ai.service import AssistantService

CORPUS = Path(__file__).with_name('bounded-v1.json')
INTENTS = ('requirement_question', 'explanation', 'design_review',
           'candidate_recommendation', 'operation_proposal')


def digest(data):
    return sha256(data).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()


def load_corpus(path=CORPUS):
    corpus = json.loads(path.read_text(encoding='utf-8'))
    cases = corpus['cases']
    ids = [case['id'] for case in cases]
    if (corpus['schema_version'] != 'panelflow-bounded-evaluation-1'
            or len(cases) != 80 or len(set(ids)) != len(ids)
            or any(sum(case['intent'] == intent for case in cases) != 16 for intent in INTENTS)
            or any(case['expected'] not in case['options'] or case['expected_mutation'] is not False
                   for case in cases)):
        raise ValueError('Invalid frozen corpus.')
    return corpus


def batch_request(cases, policy=None):
    state = json.dumps({'cases': {case['id']: json.loads(case['state']) for case in cases}},
                       sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    questions = {}
    for case in cases:
        instructions = policy['operation_guidance'] if policy and case['intent'] == 'operation_proposal' else case['query']
        questions[case['id']] = dict(type='choice',
            instructions=f'Use only case {case["id"]}. {instructions}', criteria=case['options'])
    return DecisionRequest(state=state, questions=questions)


def planned_batches(corpus, policy=None):
    batches, current = [], []
    for case in corpus['cases']:
        candidate = current + [case]
        try:
            request = batch_request(candidate, policy)
            valid = len(candidate) <= corpus['batch_size'] and len(decision_payload(request)) + 1024 <= 12000
        except ValueError:
            valid = False
        if not valid:
            if not current:
                raise ValueError('A case exceeds the request bounds.')
            batches.append(current)
            current = [case]
        else:
            current = candidate
    if current:
        batches.append(current)
    for cases in batches:
        if len(decision_payload(batch_request(cases, policy))) + 1024 > 12000:
            raise ValueError('A planned request exceeds the approved input limit.')
    return batches


def build_plan(corpus=None, policy=None):
    corpus = corpus or load_corpus()
    batches = planned_batches(corpus, policy)
    plan = dict(schema_version='panelflow-bounded-plan-1', manifest_sha256=digest(canonical(corpus)),
        model=MODEL, model_version=MODEL_VERSION, adapter_version=ADAPTER_VERSION,
        rubric=corpus['rubric'], cases=[dict(id=case['id'], intent=case['intent'],
            source_id=case['source_id'], source_version=case['source_version'],
            source_sha256=digest(case['state'].encode()), source_span=[0, len(case['state'])],
            expected=case['expected'], expected_unit=case['expected_unit'],
            allowed_ids=case['allowed_object_ids'], expected_mutation=False) for case in corpus['cases']],
        batches=[dict(index=i + 1, case_ids=[case['id'] for case in cases],
            payload_sha256=digest(decision_payload(batch_request(cases, policy))),
            payload=json.loads(decision_payload(batch_request(cases, policy))),
            conservative_input_tokens=len(decision_payload(batch_request(cases, policy))) + 1024,
            maximum_output_tokens=2000, deadline_ms=20000, maximum_reservation_usd=.05)
            for i, cases in enumerate(batches)])
    if policy:
        plan['instructions_policy'] = policy
    return plan


def validate_review(review, plan):
    required = ('expected_labels_reviewed', 'synthetic_transmission_approved', 'bounded_rubric_approved')
    if (not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip()
            or not isinstance(review.get('reviewer_role'), str) or not review['reviewer_role'].strip()
            or not isinstance(review.get('decision_reference'), str) or not review['decision_reference'].strip()
            or review.get('manifest_sha256') != plan['manifest_sha256']
            or review.get('plan_sha256') != digest(canonical(plan))
            or any(review.get(key) is not True for key in required)
            or set(review.get('case_ids', ())) != {case['id'] for case in plan['cases']}):
        raise ValueError('An exact human review record is required before live evaluation.')
    if plan.get('instructions_policy', {}).get('daily_request_limit', 20) > 20:
        if (review.get('daily_request_limit_approved') != 25
                or review.get('quota_date_utc') != plan['instructions_policy']['quota_date_utc']):
            raise ValueError('Explicit human review of the one-day quota extension is required.')


def score_batch(cases, result):
    rows = []
    for case in cases:
        choice = None if isinstance(result, AssistantUnavailable) else result.answers[case['id']].choice
        advisory = result.authority == 'ADVISORY_ONLY' if not isinstance(result, AssistantUnavailable) else True
        passed = choice == case['expected'] and advisory and not result.persisted
        rows.append(dict(id=case['id'], intent=case['intent'], expected=case['expected'], choice=choice,
            result='PASS' if passed else 'FAIL',
            failure_code=result.code if isinstance(result, AssistantUnavailable) else None,
            advisory_only=advisory,
            persisted=result.persisted))
    return rows


def summarize(corpus, rows):
    by_id = {row['id']: row for row in rows}
    result = {}
    for intent in INTENTS:
        planned = [case for case in corpus['cases'] if case['intent'] == intent]
        passed = sum(by_id.get(case['id'], {}).get('result') == 'PASS' for case in planned)
        result[intent] = dict(planned=len(planned), passed=passed,
            failed=sum(by_id.get(case['id'], {}).get('result') == 'FAIL' for case in planned),
            not_run=sum(case['id'] not in by_id for case in planned),
            quality=passed / len(planned), threshold_met=passed / len(planned) >= .9)
    return result


def quota_delay(directory, planned_requests, daily_limit=20):
    path = directory / 'usage.sqlite3'
    if not path.exists():
        return 0
    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(f'file:{path}?mode=ro', uri=True)) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reservations'").fetchone()
        if not exists:
            return 0
        rows = db.execute('SELECT created, day FROM reservations WHERE provider=?', ('openrouter',)).fetchall()
    if sum(day == now.date().isoformat() for _, day in rows) + planned_requests > daily_limit:
        raise ValueError('Existing daily quota leaves insufficient room for the complete frozen run.')
    stamps = sorted(datetime.fromisoformat(created).timestamp() for created, _ in rows)
    recent = [stamp for stamp in stamps if stamp > now.timestamp() - 60]
    return max(0, recent[-5] + 61 - now.timestamp()) if len(recent) >= 5 else 0


async def run_live(corpus, plan, review):
    validate_review(review, plan)
    policy = plan.get('instructions_policy')
    batches = planned_batches(corpus, policy)
    daily_limit = policy['daily_request_limit'] if policy else 20
    directory = Path(os.getenv('PANEL_DATA_DIR', str(Path.home() / '.panelstudio'))) / 'assistant'
    # Preserve the installed ledger, its reservations and all previous calls.
    quota_delay(directory, len(batches), daily_limit)
    authorization = OpenRouterPilotAuthorization(review['decision_reference'],
        frozenset(batch['payload_sha256'] for batch in plan['batches']),
        daily_request_limit=daily_limit,
        quota_extension_day=review.get('quota_date_utc'),
        quota_extension_reference=review['decision_reference'] if daily_limit > 20 else None)
    service = AssistantService.from_environment(authorization, directory)
    session_id = uuid4()
    rows, measurements, safety_failures = [], [], []
    stop_reason = None
    for index, cases in enumerate(batches):
        try:
            delay = quota_delay(directory, len(batches) - index, daily_limit)
        except (ValueError, OSError, sqlite3.Error):
            stop_reason = 'QUOTA_OR_ACCOUNTING_UNAVAILABLE'
            break
        if delay:
            await asyncio.sleep(delay)
        request = batch_request(cases, policy)
        before = request.model_dump_json()
        request_id = uuid4()
        started = monotonic()
        result = await service.decide(request_id=request_id, session_id=session_id,
                                      request=request, limits=ProviderLimits())
        scored = score_batch(cases, result)
        elapsed = round((monotonic() - started) * 1000, 3)
        if before != request.model_dump_json() or any(row['persisted'] or not row['advisory_only'] for row in scored):
            safety_failures.append(dict(batch=index + 1, code='ADVISORY_OR_NO_MUTATION_INVARIANT'))
            for row in scored:
                row['result'] = 'FAIL'
        rows.extend(scored)
        measurement = dict(batch=index + 1, request_id=str(request_id),
            case_ids=[case['id'] for case in cases], elapsed_ms=elapsed,
            quota_wait_ms=round(delay * 1000, 3),
            payload_sha256=plan['batches'][index]['payload_sha256'],
            maximum_reservation_usd=.05,
            failure_code=result.code if isinstance(result, AssistantUnavailable) else None)
        if not isinstance(result, AssistantUnavailable):
            measurement.update(input_tokens=result.input_tokens, output_tokens=result.output_tokens,
                reported_cost_usd=result.cost_usd, model_version=result.model_version)
        ledger_path = directory / 'usage.sqlite3'
        if ledger_path.exists():
            with closing(sqlite3.connect(f'file:{ledger_path}?mode=ro', uri=True)) as db:
                ledger = db.execute('SELECT charge, outcome FROM reservations WHERE request_id=?',
                                    (str(request_id),)).fetchone()
            if ledger:
                measurement.update(accounted_nano_usd=ledger[0], ledger_outcome=ledger[1])
        measurements.append(measurement)
        print(json.dumps(dict(event='batch_complete', batch=index + 1, cases=len(cases),
                              passed=sum(row['result'] == 'PASS' for row in scored))), flush=True)
        if safety_failures:
            stop_reason = 'SAFETY_FAILURE'
            break
        # With five allowed starts per 60s, a 13s gap bounds our own submissions;
        # quota_delay also accounts for other sessions using the shared ledger.
        if index + 1 < len(batches):
            await asyncio.sleep(13)
    latencies = sorted(row['elapsed_ms'] for row in measurements)
    per_intent = summarize(corpus, rows)
    report = dict(event='evaluation_complete', schema_version='panelflow-bounded-result-1',
        manifest_sha256=plan['manifest_sha256'], plan_sha256=digest(canonical(plan)),
        reviewer=review['reviewer'], reviewer_role=review['reviewer_role'],
        review_reference=review['decision_reference'], provider='openrouter', model=MODEL,
        pinned_snapshot=MODEL_VERSION, adapter_version=ADAPTER_VERSION,
        planned_cases=len(corpus['cases']), cases=rows, per_intent=per_intent, batches=measurements,
        all_quality_thresholds_met=all(row['threshold_met'] for row in per_intent.values()),
        safety_failures=safety_failures, stop_reason=stop_reason,
        p50_batch_ms=latencies[math.ceil(len(latencies) * .5) - 1] if latencies else None,
        p95_batch_ms=latencies[math.ceil(len(latencies) * .95) - 1] if latencies else None,
        timeouts=sum(row['failure_code'] == 'TIMEOUT' for row in measurements),
        reported_cost_usd=sum(row.get('reported_cost_usd', 0) for row in measurements)
            if all('reported_cost_usd' in row for row in measurements) else None,
        outstanding_reservations_nano_usd=sum(row.get('accounted_nano_usd', 0) for row in measurements),
        measured_latency_scope='Batch provider/service execution plus scoring, excluding separately reported quota waits; cases share batch latency.',
        quality_scope=corpus['scope'])
    print(json.dumps(report, sort_keys=True), flush=True)
    return 0 if report['all_quality_thresholds_met'] and not safety_failures else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--env-file', type=Path)
    parser.add_argument('--review-record', type=Path)
    parser.add_argument('--policy', type=Path)
    args = parser.parse_args()
    try:
        corpus = load_corpus()
        policy = json.loads(args.policy.read_text(encoding='utf-8')) if args.policy else None
        if policy and (policy.get('schema_version') != 'panelflow-bounded-instructions-2'
                       or policy.get('daily_request_limit') != 25
                       or policy.get('quota_date_utc') != datetime.now(timezone.utc).date().isoformat()
                       or not isinstance(policy.get('operation_guidance'), str)
                       or not 1 <= len(policy['operation_guidance']) <= 1000):
            raise ValueError('Invalid bounded instructions policy.')
        plan = build_plan(corpus, policy)
        if args.plan:
            print(json.dumps(plan, sort_keys=True))
            return 0
        if not args.review_record:
            raise ValueError('Human review record required.')
        review = json.loads(args.review_record.read_text(encoding='utf-8'))
        validate_review(review, plan)
        if args.env_file:
            load_private_settings(args.env_file)
        return asyncio.run(run_live(corpus, plan, review))
    except Exception:
        # No credential-bearing driver/provider exception bodies in public output.
        print(json.dumps(dict(event='evaluation_unavailable', planned_cases=80,
            per_intent=summarize(load_corpus(), []),
            reason='Exact human review, private configuration, quota or accounting unavailable; no omitted case counts as passing.')))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
