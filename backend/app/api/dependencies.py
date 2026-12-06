from fastapi import Depends, Request
from app.persistence.repositories import PersistenceError
from app.services.project_service import ProjectService
from app.services.document_service import DocumentService

def get_database(request: Request):
    error = getattr(request.app.state, 'profile_error', None)
    if error:
        raise PersistenceError(error, 'The desktop database profile is unavailable. Check setup and retry.', 503)
    db=getattr(request.app.state,'database',None)
    if db is None:
        raise PersistenceError('DATABASE_UNAVAILABLE','Configure PostgreSQL and apply the application migrations.',503)
    return db

def get_session(database=Depends(get_database)):
    with database.sessions() as session:
        yield session

def get_service(request: Request,database=Depends(get_database)):
    return ProjectService(database,getattr(request.app.state,'cad_executor',None))

def get_document_service(database=Depends(get_database)):
    return DocumentService(database)
