"""Six local API operations for the synthetic refund service."""
import json
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Path as ApiPath, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .errors import BusinessError
from .service import RefundService, Principal, authenticate

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"\S", strict=True)]
Amount = Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
Reason = Literal["DAMAGED","WRONG_ITEM","ITEM_MISSING"]
CONTRACT = Path(__file__).resolve().parent / "data" / "openapi.json"
session = HTTPBearer(auto_error=False, scheme_name="testSession")


class ClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: Identifier
    order_id: Identifier
    amount_paise: Amount
    reason: Reason


def principal(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(session)]) -> Principal:
    return authenticate(credentials.credentials if credentials and credentials.scheme.lower()=="bearer" else None)


Actor = Annotated[Principal, Depends(principal)]
PathID = Annotated[str, ApiPath(min_length=1,max_length=100,pattern=r"\S")]
ExecutionKey = Annotated[str, Header(alias="Idempotency-Key",min_length=1,max_length=100,pattern=r"\S")]


def create_app(service: RefundService) -> FastAPI:
    app=FastAPI(title="NovaCommerce synthetic refund service",version="0.2.0")
    app.state.refunds=service

    @app.exception_handler(BusinessError)
    async def handle_business(request: Request, exc: BusinessError):
        headers={"WWW-Authenticate":"Bearer"} if exc.status==401 else None
        return JSONResponse(status_code=exc.status,content=exc.body(),headers=headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError):
        # Do not echo raw submitted inputs or authorization.
        return JSONResponse(status_code=422,content={"code":"INVALID_REQUEST","message":"Request does not match the API contract.","retryable":False})

    @app.get("/v1/policy/refunds",operation_id="getRefundPolicy")
    def get_policy(actor: Actor):
        return service.get_policy(actor)

    @app.get("/v1/orders/{order_id}",operation_id="getOrder")
    def get_order(order_id: PathID,actor: Actor):
        return service.get_order(actor,order_id)

    @app.post("/v1/refund-claims",operation_id="createClaim")
    def create_claim(body: ClaimRequest,actor: Actor):
        return service.create_claim(actor,**body.model_dump())

    @app.get("/v1/refund-claims/{claim_id}",operation_id="getClaim")
    def get_claim(claim_id: PathID,actor: Actor):
        return service.get_claim(actor,claim_id)

    @app.post("/v1/refund-claims/{claim_id}/approve",operation_id="approveClaim")
    def approve_claim(claim_id: PathID,actor: Actor):
        return service.approve_claim(actor,claim_id)

    @app.post("/v1/refund-claims/{claim_id}/execute",operation_id="executeClaim")
    def execute_claim(claim_id: PathID,key: ExecutionKey,actor: Actor):
        return service.execute_claim(actor,claim_id,key)

    # Serve reviewed hand-authored spec; contract tests check routes and responses.
    # Do not expose a reset, database, fault, or privileged tool endpoint.
    app.openapi=lambda: json.loads(CONTRACT.read_text(encoding="utf-8"))
    return app
