from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_document_service
from app.models.document_api import DocumentSave, DocumentView
from app.persistence.repositories import PersistenceError
from app.services.panel_geometry import assembly_geometry

router = APIRouter(prefix='/api/v1/projects/{project_id}/document', tags=['documents'])


@router.get('', response_model=DocumentView)
def load_document(project_id: str, service=Depends(get_document_service)):
    return service.load(project_id)


@router.get('/assembly-preview')
def load_assembly_preview(project_id: str, pdm_sha256: str = Query(pattern=r'^[0-9a-f]{64}$'),
                          service=Depends(get_document_service)):
    view = service.load(project_id)
    reference = view.document.models.pdm
    pdm = view.snapshots.pdm
    if reference is None or pdm is None:
        raise PersistenceError('ASSEMBLY_PREVIEW_UNAVAILABLE', 'Generate and apply a panel design first.', 404)
    if reference.sha256 != pdm_sha256:
        raise PersistenceError('ASSEMBLY_PREVIEW_STALE', 'The saved layout changed. Reopen the project to view its cabinet.', 409)
    return {'primitives': assembly_geometry(pdm)}


@router.put('', response_model=DocumentView)
def save_document(project_id: str, data: DocumentSave, service=Depends(get_document_service)):
    return service.save(project_id, data)
