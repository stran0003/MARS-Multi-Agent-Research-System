"""REST v1. This boundary has no project directories or execution clients."""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.exceptions import HTTPException

from ..application import Commands, Queries
from ..domain.identity import ProjectId, RunId, RunRef
from ..domain.models import ApiEnvelope, ApproveProposals, Conflict, NotFound, ReadOnly, StartRun

logger = logging.getLogger("mars_workbench.http")


def error_response(code: int, detail: Any, *, request_id: str | None = None):
    data = {"detail": detail}
    if request_id:
        data["request_id"] = request_id
    body = ApiEnvelope(revision="", data=data, completeness="error")
    return JSONResponse(jsonable_encoder(body), status_code=code)


class WorkbenchRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def dispatch(request: Request):
            try:
                return await handle(request)
            except RequestValidationError as exc:
                return error_response(422, [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()])
            except HTTPException as exc:
                return error_response(exc.status_code, exc.detail)
            except NotFound as exc:
                return error_response(404, str(exc))
            except (ReadOnly, PermissionError) as exc:
                return error_response(403, str(exc))
            except Conflict as exc:
                return error_response(409, str(exc))
            except ValueError as exc:
                return error_response(422, str(exc))
            except Exception as exc:
                req_id = uuid.uuid4().hex[:8]
                logger.exception("workbench request %s failed (%s %s)", req_id, request.method, request.url.path)
                if isinstance(exc, OSError):
                    return error_response(503, "项目暂时不可访问", request_id=req_id)
                return error_response(500, "内部服务异常，请查看后端日志", request_id=req_id)

        return dispatch


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class StartBody(Input):
    run_id: str
    contract_yaml: str = Field(min_length=1)
    human_approval: StrictBool = True


class ApprovalBody(Input):
    approval_id: str = Field(min_length=1, pattern=r"\S")
    revision: str = ""
    approve: list[str] | StrictBool


class ScreenBody(Input):
    query: str = ""
    stage: str = "proposal"
    budget: int = Field(800, ge=0, le=100000)
    include_ids: list[str] = Field(default_factory=list)
    exclude_ids: list[str] = Field(default_factory=list)
    conditions: dict[str, str | int | float | bool] = Field(default_factory=dict)


def run_ref(pid: str, rid: str) -> RunRef:
    return RunRef(ProjectId(pid), RunId(rid))


def routes(queries: Queries, commands: Commands) -> APIRouter:
    router = APIRouter(prefix="/v1/projects", route_class=WorkbenchRoute)
    runs = "/{pid}/runs"
    run = runs + "/{rid}"

    @router.get("")
    def projects():
        return queries.projects()

    @router.get(runs)
    def list_runs(pid: str):
        return queries.runs(ProjectId(pid))

    @router.get(run)
    def run_detail(pid: str, rid: str):
        return queries.summary(run_ref(pid, rid))

    @router.delete(run)
    def delete_run(pid: str, rid: str):
        return commands.delete_run(run_ref(pid, rid))

    @router.get(run + "/system")
    def system(pid: str, rid: str):
        return queries.system(run_ref(pid, rid))

    @router.get(run + "/literature")
    def literature(pid: str, rid: str):
        return queries.literature(run_ref(pid, rid))

    @router.get(run + "/proposals")
    def proposals(pid: str, rid: str):
        return queries.proposals(run_ref(pid, rid))

    @router.get(run + "/evolution/nodes/{node_id}/visuals")
    def visuals(pid: str, rid: str, node_id: str):
        return queries.visuals(run_ref(pid, rid), node_id)

    @router.get(run + "/evolution")
    def evolution(pid: str, rid: str):
        return queries.evolution(run_ref(pid, rid))

    @router.get(run + "/trace")
    def trace(pid: str, rid: str, cursor: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500)):
        return queries.trace(run_ref(pid, rid), cursor, limit)

    @router.get(run + "/trace/calls/{call_id:path}")
    def trace_call(pid: str, rid: str, call_id: str):
        return queries.trace_call(run_ref(pid, rid), call_id)

    @router.get("/{pid}/memory")
    def memory(pid: str):
        return queries.memory(ProjectId(pid))

    @router.post("/{pid}/memory/screen")
    def screen(pid: str, body: ScreenBody):
        return queries.screen(ProjectId(pid), body.model_dump())

    @router.get(run + "/memory-snapshot")
    def memory_snapshot(pid: str, rid: str):
        return queries.memory_snapshot(run_ref(pid, rid))

    @router.post(runs, status_code=202)
    def start(pid: str, body: StartBody):
        return commands.start_run(StartRun(run_ref(pid, body.run_id), body.contract_yaml, body.human_approval))

    @router.post(run + "/approvals", status_code=202)
    def approve(pid: str, rid: str, body: ApprovalBody, if_match: str | None = Header(None)):
        version = if_match.strip('"') if if_match else body.revision
        if body.revision and version != body.revision:
            raise Conflict("审批版本不一致")
        command = ApproveProposals(run_ref(pid, rid), body.approval_id, version, body.approve)
        # Approval can resume a run, which reports an already running process as RuntimeError.
        try:
            return commands.approve_proposals(command)
        except RuntimeError as exc:
            return error_response(409, str(exc))

    @router.post(run + "/interrupt", status_code=202)
    def interrupt(pid: str, rid: str):
        return commands.interrupt_run(run_ref(pid, rid))

    @router.post(run + "/resume", status_code=202)
    def resume(pid: str, rid: str):
        try:
            return commands.resume_run(run_ref(pid, rid))
        except RuntimeError as exc:
            return error_response(409, str(exc))

    return router
