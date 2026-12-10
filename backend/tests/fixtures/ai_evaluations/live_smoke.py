"""Opt-in rerun of the two D05-approved synthetic payloads, without raw output logs.

Run from backend/: .venv/bin/python -m tests.fixtures.ai_evaluations.live_smoke
An optional --env-file reads only the backend provider settings, without executing
shell code. No corpus-v1 content is approved for transmission by this runner.
"""
import argparse
import asyncio
from contextlib import closing
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shlex
import sqlite3
from time import monotonic
from uuid import uuid4

from pydantic import TypeAdapter

from app.ai.contracts import ProviderLimits, ProviderUnavailableError, RequirementQuestion
from app.ai.gemini import ADAPTER_VERSION, LEDGER_FILE, GeminiPilotAuthorization, GeminiSettings, gemini_payload
from app.ai.gemini_smoke import AMBIGUOUS_PROMPT, PROMPT, _clarification_checks
from app.ai.service import configured_provider


def load_private_settings(path):
    allowed = {'AI_PROVIDER', 'GEMINI_API_KEY', 'GEMINI_MODEL', 'GEMINI_RPM',
               'GEMINI_TPM', 'GEMINI_RPD', 'PANEL_DATA_DIR'}
    for line in path.read_text(encoding='utf-8').splitlines():
        key, separator, value = line.removeprefix('export ').partition('=')
        if separator and key.strip() in allowed:
            parts = shlex.split(value, comments=True)
            if len(parts) != 1:
                raise ValueError('Invalid private provider setting.')
            os.environ.setdefault(key.strip(), parts[0])


def percentile(values, quantile):
    return sorted(values)[max(0, math.ceil(quantile * len(values)) - 1)] if values else None


async def evaluate():
    # D05 active development configuration authorizes only this model and these
    # existing prompts. A different model needs a reviewed decision and rerun.
    if os.getenv('AI_PROVIDER') != 'gemini':
        raise ValueError('Approved Gemini configuration unavailable.')
    settings = GeminiSettings.load()
    if settings.model != 'gemini-3.5-flash-lite':
        raise ValueError('Configured model differs from the D05 smoke approval.')
    output, limits = TypeAdapter(RequirementQuestion), ProviderLimits()
    directory = Path(os.getenv('PANEL_DATA_DIR', str(Path.home() / '.panelstudio'))) / 'assistant'
    cases = [('structured', PROMPT), ('ambiguous', AMBIGUOUS_PROMPT)]
    digests = {mode: sha256(gemini_payload(prompt, output, limits)).hexdigest() for mode, prompt in cases}
    policy = GeminiPilotAuthorization('D05 Gemini synthetic smoke', settings.model,
                                      frozenset(digests.values()))
    provider = configured_provider(policy, directory)
    results = []
    for mode, prompt in cases:
        request_id, session_id = uuid4(), uuid4()
        started = monotonic()
        row = dict(case=mode, payload_sha256=digests[mode], request_id=str(request_id),
                   planned_max_input_tokens=12000, planned_max_output_tokens=2000,
                   planned_reservation_tokens=14000, automatic_retries=0)
        try:
            response = await provider.generate(request_id=request_id, session_id=session_id,
                task_text=prompt, output=output, limits=limits, retry=False)
            row['checks'] = _clarification_checks(response, mode)
            row['result'] = 'PASS' if all(row['checks'].values()) else 'FAIL'
        except ProviderUnavailableError as error:
            row.update(result='FAIL', failure_code=error.code)
        row['end_to_end_ms'] = round((monotonic() - started) * 1000, 3)
        if (directory / LEDGER_FILE).is_file():
            with closing(sqlite3.connect(f'file:{directory / LEDGER_FILE}?mode=ro', uri=True)) as db:
                usage = db.execute('''SELECT model_version, input_tokens, output_tokens,
                    elapsed_ms, tokens, outcome FROM gemini_requests WHERE request_id=?''',
                    (str(request_id),)).fetchone()
            if usage:
                row['ledger'] = dict(zip(('model_version', 'input_tokens', 'output_tokens',
                    'provider_elapsed_ms', 'accounted_tokens', 'outcome'), usage))
        results.append(row)
    latencies = [row['end_to_end_ms'] for row in results]
    summary = dict(provider='gemini', model=settings.model, adapter_version=ADAPTER_VERSION,
        schema_version='1.0.0', decision='D05 approved synthetic smoke only',
        cases=results, planned=2, passed=sum(row['result'] == 'PASS' for row in results),
        p50_ms=percentile(latencies, .5), p95_ms=percentile(latencies, .95),
        deadline_ms=20000, timeouts=sum(row.get('failure_code') == 'TIMEOUT' for row in results),
        expected_free_tier_cost_usd=0, actual_billed_cost_usd=None,
        monetary_reservation_usd=None,
        cost_note='Gemini reserves request/token quotas; billing tier is not attested by the API.',
        full_quality_threshold='UNVERIFIED: no reviewed held-out live corpus')
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary['passed'] == 2 else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path)
    args = parser.parse_args()
    try:
        if args.env_file:
            load_private_settings(args.env_file)
        return asyncio.run(evaluate())
    except (OSError, ValueError, ProviderUnavailableError):
        print(json.dumps({'status': 'UNAVAILABLE', 'reason': 'Private configuration or approval unavailable.'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
