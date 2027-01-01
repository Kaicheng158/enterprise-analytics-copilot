"""Default-off, loopback-only Product Facade for PV2-04a/PV2-04b.

The app reuses the PV2-03a authentication routes and static Workspace. PV2-04a
keeps its metadata/analysis-contract path; the separately gated PV2-04b path
adds bounded private Dataset upload and redacted preview. The additional monthly flag mounts
a bounded, authenticated queue adapter without exposing tool or model choices.
"""

from __future__ import annotations

import base64
import binascii
from contextlib import contextmanager, nullcontext
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Cookie, FastAPI, Header, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import psycopg

from backend.auth.models import AuthServiceError
from backend.auth.service import LocalAuthService
from backend.auth.settings import LocalAuthSettings, load_local_auth_settings
from backend.auth.store import PostgresAuthStore
from backend.authorization import (
    AuthorizationFailure,
    ProjectAuthorizationService,
    ProjectAuthorizationSettings,
    load_project_authorization_settings,
)
from backend.datasets import DatasetPersistenceSettings, PrivateDatasetPersistenceService
from backend.datasets.private_storage import PrivateLocalBlobStore
from backend.local_auth_app import SAFE_ERRORS as AUTH_SAFE_ERRORS
from backend.local_auth_app import WORKSPACE_DIR, create_local_auth_app
from backend.product_facade.models import (
    AnalysisContractValidationResponse,
    CreatePrivateProjectRequest,
    CreatePrivateProjectRequestV2,
    DatasetListResponse,
    DatasetPreviewResponse,
    DatasetRevisionView,
    DatasetUploadMetadata,
    DatasetAnalysisTaskRequestV1,
    ProductDatasetSettings,
    ProductFacadeFailure,
    ProductFacadeSettings,
    ProductProjectView,
    ProductWorkspaceView,
    ProductProjectViewV2,
    ProductWorkspaceViewV2,
)
from backend.product_facade.datasets import (
    AuthorizedDatasetProductService,
    DatasetValidationRequired,
)
from backend.product_facade.service import ALLOWED_OPERATIONS, LocalProductFacadeService
from backend.product_facade.settings import (
    load_product_dataset_settings,
    load_product_facade_settings,
    validate_product_dataset_settings,
    validate_product_facade_settings,
)


LOGGER = logging.getLogger("uvicorn.error")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
PRODUCT_UPLOAD_DIR = Path(__file__).resolve().parents[1] / "frontend" / "product-upload"

PRODUCT_SAFE_ERRORS = {
    "product_facade_disabled": (503, "Local product access is not enabled"),
    "product_storage_unavailable": (503, "Product data is temporarily unavailable"),
    "product_contract_invalid": (422, "The product request is invalid"),
    "product_resource_unavailable": (404, "The requested resource is unavailable"),
    "product_authorization_changed": (409, "Authorization changed; refresh before continuing"),
    "product_dataset_upload_disabled": (503, "Local Dataset upload is not enabled"),
    "product_idempotency_invalid": (422, "A valid Idempotency-Key is required"),
    "product_idempotency_conflict": (409, "The Idempotency-Key was already used for another request"),
    "product_file_limit": (413, "The file exceeds the local upload limit"),
    "product_validation_unavailable": (503, "File validation could not finish"),
    "product_persistence_parse_unavailable": (503, "The storage check could not finish"),
    "product_file_invalid": (422, "The file could not be safely validated"),
    "product_quota_exceeded": (429, "The private Project storage quota is exceeded"),
    "product_reconciliation_required": (503, "The storage result requires reconciliation"),
    "product_contract_deprecated": (409, "Use the versioned idempotent Project write contract"),
}


@contextmanager
def environment_connection():
    connection = psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
    )
    try:
        yield connection
    finally:
        connection.close()


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": {"code": code, "message": message}},
    )


def _service_error(error: Exception) -> HTTPException:
    if isinstance(error, AuthServiceError):
        status_code, message = AUTH_SAFE_ERRORS.get(
            error.code, (503, "Authentication request failed")
        )
        code = error.code
    elif isinstance(error, AuthorizationFailure):
        if error.code == "authorization_disabled":
            status_code, code, message = 503, "product_authorization_disabled", "Product authorization is not enabled"
        elif error.code == "authorization_unavailable":
            status_code, code, message = 503, "product_authorization_unavailable", "Product authorization is unavailable"
        elif error.code == "authorization_contract_invalid":
            status_code, code, message = 422, "product_request_invalid", "The product request is invalid"
        else:
            status_code, code, message = 404, "product_resource_unavailable", "The requested resource is unavailable"
    elif isinstance(error, ProductFacadeFailure):
        status_code, message = PRODUCT_SAFE_ERRORS.get(
            error.code, (503, "Product request failed")
        )
        code = error.code
    else:  # pragma: no cover - callers only pass bounded service errors
        status_code, code, message = 503, "product_request_failed", "Product request failed"
    LOGGER.info("local_product_event %s", {"status": "error", "code": code})
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def create_local_product_facade_app(
    *,
    brief_enabled: bool | None = None,
    region_enabled: bool = False,
    region_grant=None,
    product_settings: ProductFacadeSettings | None = None,
    dataset_settings: ProductDatasetSettings | None = None,
    auth_settings: LocalAuthSettings | None = None,
    authorization_settings: ProjectAuthorizationSettings | None = None,
    auth_service: LocalAuthService | None = None,
    authorization_service: ProjectAuthorizationService | None = None,
    product_service: LocalProductFacadeService | None = None,
    dataset_service: AuthorizedDatasetProductService | None = None,
    retention_enabled: bool = False,
    studio_enabled: bool = False,
    studio_profile=None,
    registration=None,
    practice_deepseek: bool = False,
    local_tables: bool = False,
    connection_factory=None,
) -> FastAPI:
    if practice_deepseek:
        from backend.product_facade.studio_profile import PRACTICE_HOME
        from backend.auth.signup import Registration
        allowed_mail = (getattr(registration, "channel", None) == "local" or
                        (type(registration) is Registration and registration.owner_delivery is True
                         and registration.channel == "brevo" and registration.profile is studio_profile))
        if (practice_deepseek is not True or not local_tables or not studio_enabled or not studio_profile
                or studio_profile.root != PRACTICE_HOME or not allowed_mail):
            raise ValueError("DeepSeek practice requires the dedicated loopback profile")
    facade_settings = validate_product_facade_settings(
        product_settings or load_product_facade_settings()
    )
    local_dataset_settings = validate_product_dataset_settings(
        dataset_settings or load_product_dataset_settings()
    )
    local_auth_settings = auth_settings or load_local_auth_settings()
    if local_auth_settings.allowed_origin.rstrip("/") != facade_settings.allowed_origin.rstrip("/"):
        raise ValueError("Product Facade and authentication origins must match")
    if studio_profile is not None:
        from backend.product_facade.studio_profile import StudioProfile, require
        require(type(studio_profile) is StudioProfile and studio_enabled is True
                and retention_enabled is True and region_enabled is True and brief_enabled is True
                and connection_factory == studio_profile.connections
                and facade_settings.allowed_origin == studio_profile.origin
                and local_auth_settings.cookie_name == studio_profile.cookie
                and local_auth_settings.rate_limit_secret.get_secret_value() == studio_profile.rate
                and local_dataset_settings.storage_root == str(studio_profile.storage)
                and not any((auth_service, authorization_service, product_service, dataset_service)))
        require(StudioProfile.load(studio_profile.root) == studio_profile)
    connections = connection_factory or environment_connection
    local_auth_service = auth_service or LocalAuthService(
        PostgresAuthStore(connections), settings=local_auth_settings
    )
    project_authorization = authorization_service or ProjectAuthorizationService(
        connections,
        settings=authorization_settings or load_project_authorization_settings(),
    )
    local_product_service = product_service or LocalProductFacadeService(
        connections,
        project_authorization,
        settings=facade_settings,
    )
    local_dataset_service = dataset_service
    if local_dataset_service is None and local_dataset_settings.enabled:
        blob_store = PrivateLocalBlobStore(Path(local_dataset_settings.storage_root))
        persistence = PrivateDatasetPersistenceService(
            connections,
            blob_store,
            settings=DatasetPersistenceSettings(enabled=True),
        )
        local_dataset_service = AuthorizedDatasetProductService(
            connections,
            project_authorization,
            persistence,
            facade_settings=facade_settings,
            dataset_settings=local_dataset_settings,
        )

    if registration is not None and (not local_tables or registration.profile is not studio_profile):
        raise ValueError("Registration requires its isolated Studio")
    app = create_local_auth_app(
        registration=registration,
        settings=local_auth_settings,
        service=local_auth_service,
        connection_factory=connections,
        mount_workspace=False,
    )
    app.title = "Enterprise Analytics Copilot Local Product Facade"
    hybrid = None
    app.state.registration = registration
    expected = urlsplit(facade_settings.allowed_origin)
    expected_origin = f"{expected.scheme}://{expected.netloc}"

    @app.exception_handler(RequestValidationError)
    async def safe_validation_error(request: Request, error: RequestValidationError):
        if hybrid is not None and (request.url.path.rstrip("/").endswith("/ask")
                                   or request.url.path.rstrip("/") == "/product-api/v2/model-access"):
            return _error("product_request_invalid", "Invalid request", 422)
        if request.url.path.startswith("/auth-api/recovery/"):
            return _error("auth_request_invalid", "Invalid recovery request", 422)
        if not request.url.path.startswith("/product-api/"):
            fields = sorted({str(item["loc"][-1]) for item in error.errors() if item.get("loc")})
            return _error(
                "auth_request_invalid",
                "Check the allowed account and password fields",
                422,
            ) if not fields else JSONResponse(
                status_code=422,
                content={"detail": {"code": "auth_request_invalid", "message": "Check the allowed account and password fields", "fields": fields}},
            )
        fields = sorted(
            {
                str(item["loc"][-1])
                for item in error.errors()
                if item.get("loc") and isinstance(item["loc"][-1], (str, int))
            }
        )
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": "product_request_invalid",
                    "message": "Check the allowed product request fields",
                    "fields": fields,
                }
            },
        )

    @app.middleware("http")
    async def product_same_origin_boundary(request: Request, call_next):
        if hybrid is not None:
            path = request.url.path.rstrip("/")
            if (path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")
                    or "tests" in path.split("/") or path.endswith(".map")):
                return _error("unavailable", "Not available", 404)
            if request.url.query and (path.endswith("/ask") or path == "/product-api/v2/model-access"):
                return _error("product_request_invalid", "Invalid request", 400)
        if request.url.path.startswith("/product-api/"):
            origin = request.headers.get("origin")
            fetch_site = request.headers.get("sec-fetch-site", "").lower()
            if fetch_site and fetch_site != "same-origin":
                return _error("product_cross_site", "Product access accepts same-origin requests only", 403)
            if origin is not None and origin.rstrip("/") != expected_origin:
                return _error("product_cross_site", "Product access accepts same-origin requests only", 403)
            if request.method not in SAFE_METHODS and origin is None:
                return _error("product_origin_required", "Product writes require a same-origin Origin", 403)
        response = await call_next(request)
        if hybrid is not None:
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def read_principal(session_token: str | None):
        try:
            principal, _ = local_auth_service.require_principal(session_token)
            return principal
        except AuthServiceError as error:
            raise _service_error(error) from None

    def write_principal(session_token: str | None, csrf_token: str | None):
        try:
            return local_auth_service.require_write_principal(session_token, csrf_token)
        except AuthServiceError as error:
            raise _service_error(error) from None

    from backend.product_facade.settings import _boolean

    monthly = _boolean("PRODUCT_MONTHLY_BRIEF_ENABLED") if brief_enabled is None else brief_enabled
    if region_enabled and (not monthly or region_enabled is not True):
        raise ValueError("Regional follow-up requires monthly briefs")
    if retention_enabled:
        if not (retention_enabled is True and monthly and connection_factory and dataset_service is None):
            raise ValueError("Disposable monthly Workspace required")
        from backend.product_facade.retention import mount_retention
        mount_retention(app, local_dataset_service, local_auth_settings.cookie_name,
                        read_principal, write_principal, studio_profile)
    if monthly:
        if not (monthly is True and facade_settings.enabled and local_auth_settings.enabled
                and local_dataset_settings.enabled and local_dataset_service is not None
                and local_dataset_service._authorization._settings.enabled):
            raise ValueError("Monthly briefs require local authentication, project access and upload")
        from backend.product_facade.brief_routes import mount_briefs

        report_read = studio_profile.report_read if studio_profile is not None else nullcontext
        mount_briefs(app, local_dataset_service, local_auth_settings.cookie_name,
                     read_principal, write_principal, report_read=report_read)

        # Only trusted, packaged markup. The feature flag is known before the first
        # render, so a slow or failed session lookup cannot fall back to sample data.
        workspace = (WORKSPACE_DIR / "index.html").read_text(encoding="utf-8")
        upload = (PRODUCT_UPLOAD_DIR / "index.html").read_text(encoding="utf-8")
        _, opening, body = upload.partition("<!-- BEGIN DATASET PANEL -->")
        body, closing, _ = body.partition("<!-- END DATASET PANEL -->")
        if not opening or not closing or "</body>" not in workspace:
            raise ValueError("Missing monthly workspace template")
        document = workspace.replace(
            "</body>", f'<template id="monthly-template">{body}</template></body>'
        )

        marker = '<meta name="access-watch" content="1">'
        if retention_enabled:
            document = document.replace("</head>", marker + "</head>")
        if region_enabled:
            from fastapi.responses import FileResponse
            from backend.product_facade.regional_routes import mount_regions

            mount_regions(app, local_dataset_service, local_auth_settings.cookie_name,
                          read_principal, write_principal, region_grant, report_read=report_read)
            assets = PRODUCT_UPLOAD_DIR.parent / "monthly-regions"
            document = document.replace(
                "</head>", '<link rel="stylesheet" href="/monthly-regions/panel.css"></head>'
            )

            @app.get("/dataset-upload/app.js", include_in_schema=False)
            def regional_upload_module():
                return FileResponse(assets / "panel.js", headers={"Cache-Control": "no-store"})

            @app.get("/monthly-regions/base.js", include_in_schema=False)
            def original_upload_module():
                return FileResponse(PRODUCT_UPLOAD_DIR / "app.js")

            @app.get("/monthly-regions/panel.css", include_in_schema=False)
            def regional_style():
                return FileResponse(assets / "panel.css")

        @app.get("/", include_in_schema=False)
        @app.get("/index.html", include_in_schema=False)
        def monthly_workspace():
            return HTMLResponse(document)

    @app.get("/product-api/config")
    def product_config():
        return {
            "response_version": "local-product-config-v1",
            "enabled": facade_settings.enabled,
            "policy_version": facade_settings.policy_version,
            "allowed_operations": ALLOWED_OPERATIONS,
            "dataset_upload": local_dataset_settings.enabled,
            "analysis_execution": monthly,
            **({"monthly_brief": True} if monthly else {}),
            **({"retention": True} if retention_enabled else {}),
            "public_access": False,
        }

    def require_dataset_service() -> AuthorizedDatasetProductService:
        if not local_dataset_settings.enabled or local_dataset_service is None:
            raise _service_error(ProductFacadeFailure("product_dataset_upload_disabled"))
        return local_dataset_service

    @app.get("/product-api/v2/workspace", response_model=ProductWorkspaceViewV2)
    def product_workspace_v2(
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return require_dataset_service().workspace(principal)
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.post(
        "/product-api/v2/projects",
        response_model=ProductProjectViewV2,
        status_code=status.HTTP_201_CREATED,
    )
    def create_project_v2(
        request_body: CreatePrivateProjectRequestV2,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
        csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    ):
        principal = write_principal(session_token, csrf_token)
        try:
            return require_dataset_service().create_project(
                principal, request_body, idempotency_key=idempotency_key or ""
            )
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.get("/product-api/v2/projects/{project_id}", response_model=ProductProjectViewV2)
    def get_project_v2(
        project_id: UUID,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return require_dataset_service().get_project(principal, project_id)
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.post(
        "/product-api/v2/projects/{project_id}/datasets",
        response_model=DatasetRevisionView,
        status_code=status.HTTP_201_CREATED,
    )
    async def upload_dataset_v2(
        project_id: UUID,
        request: Request,
        metadata_json: str | None = Header(default=None, alias="X-Dataset-Metadata"),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
        csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    ):
        principal = write_principal(session_token, csrf_token)
        service = require_dataset_service()
        if (
            metadata_json is None
            or not metadata_json.isascii()
            or len(metadata_json) > local_dataset_settings.max_schema_header_bytes * 2
        ):
            raise _service_error(ProductFacadeFailure("product_contract_invalid"))
        try:
            padded = metadata_json + "=" * (-len(metadata_json) % 4)
            decoded_metadata = base64.b64decode(padded, altchars=b"-_", validate=True)
            if len(decoded_metadata) > local_dataset_settings.max_schema_header_bytes:
                raise ValueError
            metadata = DatasetUploadMetadata.model_validate_json(decoded_metadata)
        except (binascii.Error, UnicodeError, ValueError):
            raise _service_error(ProductFacadeFailure("product_contract_invalid")) from None
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        allowed_content_types = {
            ".csv": {"text/csv", "application/csv", "application/octet-stream"},
            ".xlsx": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "application/octet-stream",
            },
        }
        suffix = ".xlsx" if metadata.filename.endswith(".xlsx") else ".csv"
        if content_type not in allowed_content_types[suffix]:
            raise _service_error(ProductFacadeFailure("product_file_invalid"))
        raw_length = request.headers.get("content-length")
        if raw_length is not None:
            try:
                if int(raw_length) < 1 or int(raw_length) > local_dataset_settings.max_file_bytes:
                    raise _service_error(ProductFacadeFailure("product_file_limit"))
            except ValueError:
                raise _service_error(ProductFacadeFailure("product_contract_invalid")) from None
        source = bytearray()
        async for chunk in request.stream():
            source.extend(chunk)
            if len(source) > local_dataset_settings.max_file_bytes:
                raise _service_error(ProductFacadeFailure("product_file_limit"))
        try:
            return service.upload(
                principal,
                project_id,
                metadata,
                bytes(source),
                idempotency_key=idempotency_key or "",
            )
        except DatasetValidationRequired as error:
            return JSONResponse(
                status_code=422,
                content={
                    "detail": {
                        "code": "dataset_validation_required",
                        "message": "Confirm or correct the reported Dataset quality issues",
                        "quality": error.quality.model_dump(mode="json"),
                    }
                },
            )
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.get(
        "/product-api/v2/projects/{project_id}/datasets",
        response_model=DatasetListResponse,
    )
    def list_datasets_v2(
        project_id: UUID,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return require_dataset_service().list_revisions(principal, project_id)
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.get(
        "/product-api/v2/projects/{project_id}/datasets/{dataset_revision_id}",
        response_model=DatasetRevisionView,
    )
    def get_dataset_revision_v2(
        project_id: UUID,
        dataset_revision_id: UUID,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return require_dataset_service().get_revision(
                principal, project_id, dataset_revision_id
            )
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.get(
        "/product-api/v2/projects/{project_id}/datasets/{dataset_revision_id}/preview",
        response_model=DatasetPreviewResponse,
    )
    def preview_dataset_v2(
        project_id: UUID,
        dataset_revision_id: UUID,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return require_dataset_service().preview(
                principal, project_id, dataset_revision_id
            )
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.get("/product-api/workspace", response_model=ProductWorkspaceView)
    def product_workspace(
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return local_product_service.workspace(principal)
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.post(
        "/product-api/projects",
        response_model=ProductProjectView,
        status_code=status.HTTP_201_CREATED,
    )
    def create_project(
        _request_body: CreatePrivateProjectRequest,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
        csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    ):
        principal = write_principal(session_token, csrf_token)
        try:
            if local_dataset_settings.enabled:
                raise ProductFacadeFailure("product_contract_deprecated")
            return local_product_service.create_private_project(principal)
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.get("/product-api/projects/{project_id}", response_model=ProductProjectView)
    def get_project(
        project_id: UUID,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
    ):
        principal = read_principal(session_token)
        try:
            return local_product_service.get_project(principal, project_id)
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    @app.post(
        "/product-api/projects/{project_id}/analysis-contracts/validate",
        response_model=AnalysisContractValidationResponse,
    )
    def validate_analysis_contract(
        project_id: UUID,
        request_body: DatasetAnalysisTaskRequestV1,
        session_token: str | None = Cookie(default=None, alias=local_auth_settings.cookie_name),
        csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    ):
        principal = write_principal(session_token, csrf_token)
        try:
            return local_product_service.validate_analysis_request(
                principal, project_id, request_body
            )
        except (AuthorizationFailure, ProductFacadeFailure) as error:
            raise _service_error(error) from None

    app.state.product_facade_enabled = facade_settings.enabled
    app.state.product_facade_policy_version = facade_settings.policy_version
    app.state.product_service = local_product_service
    app.state.analysis_execution_enabled = monthly
    app.state.product_dataset_service = local_dataset_service
    app.state.dataset_upload_enabled = local_dataset_settings.enabled
    if local_dataset_settings.enabled:
        app.mount(
            "/dataset-upload",
            StaticFiles(directory=PRODUCT_UPLOAD_DIR, html=True),
            name="dataset-upload",
        )
    if studio_enabled:
        if not (studio_enabled is True and retention_enabled and region_enabled
                and expected_origin == (studio_profile.origin if studio_profile else "http://127.0.0.1:8816")):
            raise ValueError("Studio requires a scoped local profile")
        from backend.product_facade.studio import mount_studio
        from backend.product_facade.studio_account import mount_profile
        mount_profile(app, PostgresAuthStore(connections), local_auth_settings.cookie_name,
                      write_principal, _service_error)
        from backend.product_facade.studio_mapping import mount_inspection
        mount_inspection(app, local_dataset_service, local_auth_settings.cookie_name, write_principal)
        mount_studio(app, local_dataset_service, local_auth_settings.cookie_name,
                     read_principal, write_principal, region_grant, persistent=studio_profile is not None,
                     report_read=report_read)
        # Existing UAT processes retain their original document and lifecycle policy.
        studio_shell = (PRODUCT_UPLOAD_DIR.parent / "studio" / "index.html").read_text(encoding="utf-8")
        studio_shell = studio_shell.replace("</head>", marker + '<meta name="studio-foundation"><meta name="studio-profile-edit"></head>')

        if local_tables:
            from backend.local_tables.projects import mount_projects
            from backend.local_tables.routes import mount
            from backend.local_tables.scope_journal import offline_planner
            from backend.local_tables.live_studio import configured
            from backend.product_facade.studio_profile import PRACTICE_HOME, durable_tables, profile_port
            if studio_profile is None or not (durable_tables(studio_profile.root) or profile_port(studio_profile.root) == 8836):
                raise ValueError("Dedicated local profiles required")
            from backend.local_tables.model_access import configured_access, mount_model_access
            if practice_deepseek:
                from backend.local_tables.practice_access import load_access
                hybrid = load_access(studio_profile)
            else:
                hybrid = configured_access(studio_profile)
            live = None
            if hybrid is not None:
                mount_model_access(app, hybrid, local_auth_settings.cookie_name,
                                   read_principal, write_principal)
                app.state.forget_model_session = hybrid.forget
                studio_shell = studio_shell.replace("</head>", '<meta name="studio-hybrid"></head>')
            elif profile_port(studio_profile.root) == 8846:
                live = configured(studio_profile.root)
            mount(app, local_dataset_service, local_auth_settings.cookie_name,
                  read_principal, write_principal, studio_profile,
                  planner=None if live or hybrid else offline_planner(studio_profile),
                  live=live, hybrid=hybrid)
            mount_projects(app, local_dataset_service, local_auth_settings.cookie_name,
                           read_principal, write_principal)
            studio_shell = studio_shell.replace("</head>", '<meta name="studio-projects"></head>')
            if studio_profile.root == PRACTICE_HOME:
                studio_shell = studio_shell.replace("</head>", '<meta name="studio-practice"></head>')
            mode = "persistent" if durable_tables(studio_profile.root) else "temporary"
            studio_shell = studio_shell.replace("</head>", f'<meta name="local-tables" content="{mode}"></head>')

        @app.get("/studio/", include_in_schema=False)
        @app.get("/studio/index.html", include_in_schema=False)
        def studio_document():
            html = studio_shell
            # The rehearsal profiles supply two public CSVs, never uploads.
            examples = getattr(app.state, "weekly_examples", None)
            if local_tables and examples:
                encoded = ".".join(base64.b64encode(data).decode("ascii") for data in examples)
                html = html.replace("</head>", f'<meta name="weekly-examples" content="{encoded}"></head>')
                if getattr(app.state, "enterprise_demo", False):
                    html = html.replace("</head>", '<meta name="enterprise-demo" content="synthetic"></head>')
                if getattr(app.state, "weekly_monitor", False):
                    html = html.replace("</head>", '<meta name="weekly-monitor" content="project">'
                                        '<meta name="weekly-mail" content="preview"></head>')
            return HTMLResponse(html, headers={"Cache-Control": "no-store"})

        app.mount("/studio", StaticFiles(directory=PRODUCT_UPLOAD_DIR.parent / "studio",
                                          html=True), name="studio")
    app.mount("/", StaticFiles(directory=WORKSPACE_DIR, html=True), name="workspace")
    return app


app = create_local_product_facade_app()


__all__ = ["create_local_product_facade_app"]
