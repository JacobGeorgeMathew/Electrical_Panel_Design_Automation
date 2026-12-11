"""Run the owner-approved synthetic smoke test with backend process configuration."""
import argparse
import asyncio
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from pydantic import TypeAdapter

from app.ai.contracts import ProviderLimits, ProviderUnavailableError, RequirementQuestion
from app.ai.gemini import (
    LEDGER_FILE, GeminiAPIError, GeminiPilotAuthorization, GeminiSettings, gemini_payload, minimal_payload,
)
from app.ai.service import configured_provider

PROMPT = (
    'Synthetic fixture for a prototype distribution board. The nominal_voltage field, '
    'which uses volts, is blank. Return one clarification question for this field in '
    'the supplied schema. Preserve uncertainty and do not propose an engineering value.'
)
AMBIGUOUS_PROMPT = (
    'Synthetic fixture for a prototype distribution board. The feeder_current field '
    'has the handwritten entry "18" without a unit. PanelFlow stores this field in amperes. '
    'The expected_unit field describes the unit PanelFlow stores, whereas the question '
    'must ask which unit the author used. The note does not establish that unit. Return '
    'one clarification question without converting or approving the entry.'
)


async def smoke(mode: str = 'structured') -> int:
    if os.getenv('AI_PROVIDER') != 'gemini':
        print('Gemini smoke requires AI_PROVIDER=gemini.')
        return 1
    try:
        settings = GeminiSettings.load()
    except ProviderUnavailableError:
        print('Gemini backend settings are unavailable or invalid.')
        return 1
    output = TypeAdapter(RequirementQuestion)
    limits = ProviderLimits()
    prompt = AMBIGUOUS_PROMPT if mode == 'ambiguous' else PROMPT
    digest = sha256(gemini_payload(prompt, output, limits)).hexdigest()
    minimal_digest = sha256(minimal_payload(limits)).hexdigest()
    policy = GeminiPilotAuthorization('D05 Gemini synthetic smoke', settings.model,
                                      frozenset({digest, minimal_digest}))
    # Use the same ledger directory as future configured application calls.
    data_dir = Path(os.getenv('PANEL_DATA_DIR', str(Path.home() / '.panelstudio')))
    directory = data_dir / 'assistant'
    request_id = uuid4()
    try:
        provider = configured_provider(policy, directory)
        if mode == 'model':
            evidence = await provider.check_model(request_id, retry=False)
            evidence.update(model=settings.model, rpm=settings.rpm, tpm=settings.tpm, rpd=settings.rpd)
            print(json.dumps(evidence, sort_keys=True))
            return 0 if evidence['model_name_matches'] and evidence['supports_generate_content'] else 1
        if mode == 'minimal':
            evidence = await provider.check_minimal(request_id, retry=False)
            counts = _usage_record(directory, request_id)
            usage = evidence['usage']
            if counts is None or counts[:2] != (usage['input_tokens'], usage['output_tokens']):
                print('Gemini smoke could not reconcile the minimal response usage.')
                return 1
            evidence['ok_answer_verified'] = True
            evidence['ledger_reconciled'] = True
            print(json.dumps(evidence, sort_keys=True))
            return 0
        result = await provider.generate(
            request_id=request_id, session_id=uuid4(), task_text=prompt, output=output, limits=limits,
            retry=False,
        )
    except GeminiAPIError as exc:
        print(json.dumps(exc.diagnostic, sort_keys=True))
        return 1
    except ProviderUnavailableError as exc:
        print(f'Gemini smoke failed ({exc.code}).')
        return 1

    checks = _clarification_checks(result, mode)
    if not all(checks.values()):
        print(json.dumps({'model': settings.model, 'structured_clarification': 'FAIL',
                          'fixture': mode, 'checks': checks}, sort_keys=True))
        return 1
    counts = _usage_record(directory, request_id)
    if counts is None:
        print('Gemini smoke could not verify the usage record.')
        return 1
    print(json.dumps({'model': settings.model, 'structured_clarification': 'PASS',
                      'requirement_id': result.requirement_id, 'reason': result.reason,
                      'expected_unit': result.expected_unit, 'question': result.question,
                      'input_tokens': counts[0], 'output_tokens': counts[1], 'elapsed_ms': counts[2]},
                     sort_keys=True))
    return 0


def _clarification_checks(result: RequirementQuestion, mode: str) -> dict[str, bool]:
    ambiguous = mode == 'ambiguous'
    expected = (('feeder_current', 'ambiguous_unit', 'A') if ambiguous
                else ('nominal_voltage', 'missing', 'V'))
    allowed_numbers = {'18'} if ambiguous else set()
    question = result.question
    checks = {
        'requirement_matches': result.requirement_id == expected[0],
        'reason_matches': result.reason == expected[1],
        'expected_unit_matches': result.expected_unit == expected[2],
        'is_question': question.rstrip().endswith('?'),
        'has_no_new_numbers': not (set(re.findall(r'\d+(?:[.,]\d+)?', question)) - allowed_numbers),
    }
    if ambiguous:
        checks['asks_for_source_unit'] = bool(re.search(
            r'\b(?:(?i:units?|amps?|amperes?|milliamps?|milliamperes?)|mA|kA|A)\b', question,
        ))
    return checks


def _usage_record(directory, request_id):
    try:
        with closing(sqlite3.connect(directory / LEDGER_FILE)) as db:
            return db.execute('''
                SELECT input_tokens, output_tokens, elapsed_ms FROM gemini_requests
                WHERE request_id=? AND outcome='OK' AND tokens=input_tokens+output_tokens
            ''', (str(request_id),)).fetchone()
    except sqlite3.Error:
        return None


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('model', 'minimal', 'structured', 'ambiguous'),
                        nargs='?', default='structured')
    raise SystemExit(asyncio.run(smoke(parser.parse_args().mode)))
