from contextlib import asynccontextmanager
import logging
from threading import Lock
from app.jobs.runner import JobRunner
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError,IntegrityError
from app.api import routes_projects,routes_requirements,routes_design,routes_schematic,routes_layout,routes_cad,routes_validation,routes_catalog,routes_assets
from app.persistence.config import Settings,ConfigurationError
from app.persistence.database import Database
from app.persistence.repositories import PersistenceError
from app.services.design_errors import DesignError
from app.api import routes_assistant, routes_documents, routes_operations, routes_jobs
from app.observability import RequestDiagnostics, public, emit, safe_code, configure
from app.security.local_session import LocalSession, LocalBoundary

def create_app(database=None, *, local_session=None):
    local_session = local_session or LocalSession.load()

    def check_desktop_profile(app):
        from app.persistence.desktop_profile import SetupError
        from app.persistence.desktop_setup import readiness
        with app.state.profile_lock:
            if app.state.database is not None:
                try:
                    readiness(app.state.database, app.state.desktop_profile)
                    draining = getattr(app.state, 'desktop_draining', None)
                    if app.state.cad_executor is None and (draining is None or not draining.is_set()):
                        app.state.cad_executor = JobRunner(app.state.database)
                        app.state.cad_executor.start()
                    app.state.profile_error = None
                except SetupError as exc:
                    app.state.profile_error = exc.code
            return app.state.profile_error

    @asynccontextmanager
    async def lifespan(app):
        diagnostic_handler, previous_handlers = configure()
        db=database
        profile_dir = getattr(app.state, 'desktop_profile_directory', None)
        if profile_dir is not None:
            from app.persistence.desktop_profile import DesktopProfile, SetupError
            from app.persistence.desktop_setup import protect_database
            app.state.profile_lock = Lock()
            app.state.profile_error = 'PROFILE_REQUIRED'
            try:
                profile = DesktopProfile.load(profile_dir)
                db = Database(profile.settings())
                protect_database(db, profile)
                app.state.desktop_profile = profile
            except SetupError as exc:
                app.state.profile_error = exc.code
        elif db is None:
            try: db=Database(Settings.load())
            except ConfigurationError: pass
        app.state.database=db
        app.state.cad_executor=None
        # A configured database can become available after startup. The durable
        # consumer already retries unavailable connections and expired leases;
        # readiness must not permanently disable it for this process lifetime.
        if profile_dir is not None:
            check_desktop_profile(app)
        elif db is not None:
            app.state.cad_executor=JobRunner(db)
            app.state.cad_executor.start()
        try:
            yield
        finally:
            if app.state.cad_executor is not None:
                app.state.cad_executor.shutdown(drain=getattr(app.state, 'desktop_draining', None) is not None)
            if db is not None: db.close()
            logging.getLogger().handlers = previous_handlers
            diagnostic_handler.close()

    app=FastAPI(title='Automated Electrical Panel Design Platform API',version='1.1.0',lifespan=lifespan)
    from app.persistence.desktop_profile import SetupError

    @app.exception_handler(SetupError)
    async def profile_error_handler(request, exc):
        return JSONResponse(status_code=503,content={'error':{'code':exc.code,
            'message':'The desktop database profile is unavailable. Check setup and retry.'}})
    app.state.local_session = local_session
    app.include_router(routes_documents.router)
    app.include_router(routes_operations.router)
    app.include_router(routes_assistant.router)
    app.include_router(routes_jobs.router)
    app.include_router(routes_cad.capability_router)
    @app.exception_handler(DesignError)
    async def design_error_handler(request,exc):
        return JSONResponse(status_code=422,content=exc.as_dict())
    @app.exception_handler(PersistenceError)
    async def persistence_error_handler(request,exc):
        emit('public_error', code=exc.code)
        return JSONResponse(status_code=exc.status,content={'error':{'code':safe_code(exc.code),'message':public(exc.message)}})
    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request,exc):
        # Pydantic's input/ctx and custom messages can contain arbitrary answers.
        return JSONResponse(status_code=422,content={'error': {'code': 'INVALID_REQUEST',
            'message': 'Request does not match the application contract.', 'details': [
                {'type': safe_code(e['type'].upper())} for e in exc.errors()[:100]]}})
    @app.exception_handler(Exception)
    async def unexpected_error_handler(request,exc):
        emit('public_error', code='INTERNAL_ERROR')
        return JSONResponse(status_code=500,content={'error':{'code':'INTERNAL_ERROR',
            'message':'The operation could not complete. Your saved data is retained.'}})
    @app.exception_handler(SQLAlchemyError)
    async def database_error_handler(request,exc):
        conflict=isinstance(exc,IntegrityError)
        return JSONResponse(status_code=409 if conflict else 503,content={'error':{
            'code':'PERSISTENCE_CONFLICT' if conflict else 'DATABASE_UNAVAILABLE',
            'message':'This operation conflicts with saved data.' if conflict else 'PostgreSQL is unavailable. Check the service and application migrations.'}})
    app.add_middleware(LocalBoundary, session=local_session)
    app.add_middleware(CORSMiddleware,allow_origins=sorted(local_session.origins),
        allow_credentials=False,allow_methods=['GET','POST','PATCH','PUT','DELETE','OPTIONS'],
        allow_headers=['Content-Type', 'Idempotency-Key', 'X-Panel-Session', 'X-Panel-Bootstrap', 'X-Panel-Launch'],
        expose_headers=['X-Request-ID', 'X-Panel-Desktop'])
    app.add_middleware(RequestDiagnostics)
    for module in (routes_projects,routes_requirements,routes_design,routes_schematic,routes_layout,routes_cad,routes_validation,routes_catalog,routes_assets):
        app.include_router(module.router)
    @app.get('/health')
    def health():
        return {'status':'HEALTHY','service':'Electrical Panel Design Engine','archetypes':['DB'],'models':['CEM','PDM']}
    @app.get('/ready')
    def ready():
        proof = getattr(app.state, 'desktop_launch_proof', None)
        headers = {'X-Panel-Desktop': proof, 'Cache-Control': 'no-store'} if proof else None
        if getattr(app.state, 'desktop_profile_directory', None) is not None:
            error = check_desktop_profile(app)
            return JSONResponse(status_code=503 if error else 200, headers=headers, content={
                'status': 'NOT_READY' if error else 'READY', 'code': error,
                'database': 'unavailable_or_setup_required' if error else 'available'})
        db=getattr(app.state,'database',None)
        ok=db is not None and db.ready()
        return JSONResponse(status_code=200 if ok else 503,content={'status':'READY' if ok else 'NOT_READY',
            'database':'available' if ok else 'unavailable_or_migrations_required'})
    return app

app=create_app()
