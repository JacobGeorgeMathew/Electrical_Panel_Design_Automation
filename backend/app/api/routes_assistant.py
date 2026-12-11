"""Assistant preview and explicit Apply/Reject under the local session boundary."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.routing import APIRoute

from app.ai.contracts import RequirementQuestion
from app.ai.provider import strict_json
from app.api.dependencies import get_database
from app.models.ai_proposal import (
    AIProposalApplied, AIProposalReview, ProposalDecision, ProposalDecisionRequest, ProposalID,
    RequirementProposalRequest,
)
from app.models.identity import StableID
from app.persistence.repositories import PersistenceError
from app.services.ai_proposals import AIProposalService


class AssistantRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded_request(request: Request):
            if request.method == 'POST':
                if len(request.headers.getlist('idempotency-key')) > 1:
                    raise PersistenceError('INVALID_REQUEST', 'Provide a single idempotency key.', 422)
                body = bytearray()
                async for chunk in request.stream():
                    if len(body) + len(chunk) > 65536:
                        raise PersistenceError('AI_PROPOSAL_TOO_LARGE', 'Assistant requests are limited to 64 KiB.', 413)
                    body.extend(chunk)
                try:
                    strict_json(body)
                except (ValueError, RecursionError):
                    raise PersistenceError('INVALID_REQUEST', 'Request must contain valid, unambiguous JSON.', 422) from None

                async def receive_body():
                    return {'type': 'http.request', 'body': bytes(body), 'more_body': False}

                request = Request(request.scope, receive=receive_body)
            response = await handler(request)
            response.headers['Cache-Control'] = 'no-store'
            return response

        return bounded_request


router = APIRouter(prefix='/api/v1/projects/{project_id}/assistant/proposals', tags=['assistant'],
                   route_class=AssistantRoute)


def get_assistant_proposals(database=Depends(get_database)):
    return AIProposalService(database)


ProposalService = Annotated[AIProposalService, Depends(get_assistant_proposals)]
IdempotencyKey = Annotated[StableID, Header(alias='Idempotency-Key', max_length=200)]


@router.post('/requirements/preview', response_model=AIProposalReview | RequirementQuestion)
def preview_requirement(project_id: StableID, data: RequirementProposalRequest, service: ProposalService):
    return service.preview_requirement(project_id, data)


@router.get('/{proposal_id}', response_model=AIProposalReview)
def review(project_id: StableID, proposal_id: ProposalID, service: ProposalService):
    return service.review(project_id, proposal_id)


@router.post('/{proposal_id}/reject', response_model=ProposalDecision)
def reject(project_id: StableID, proposal_id: ProposalID, data: ProposalDecisionRequest, service: ProposalService):
    return service.reject(project_id, proposal_id, data)


@router.post('/{proposal_id}/apply', response_model=AIProposalApplied)
def apply(project_id: StableID, proposal_id: ProposalID, data: ProposalDecisionRequest,
          idempotency_key: IdempotencyKey, service: ProposalService):
    return service.apply(project_id, proposal_id, data, idempotency_key)
