"""Command bar, conversation, research confirmation and discussion routes."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from mars_app.presentation import output_view, task_view


class AskRequest(BaseModel):
    text: str = Field(min_length=1)
    context: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


class ConfirmRequest(BaseModel):
    name: str
    contract: dict[str, Any]
    start: bool = False
    environment: str | None = None


class CommandConfirm(BaseModel):
    contract: dict[str, Any] | None = None
    name: str | None = None
    environment: str | None = None


class DiscussionTurn(BaseModel):
    text: str = ''
    id: str = ''
    request_id: str = ''


class MinutesConfirmation(BaseModel):
    minutes: dict[str, Any]
    sections: list[str]
    actor: str = 'human'


def routes(api: Callable, named_evidence=None) -> APIRouter:
    router = APIRouter()

    def output(value):
        root = getattr(api(), 'project_root', None)
        return output_view(value, Path(root) / 'runs' if root else None)

    @router.post("/api/ask")
    def ask(body: AskRequest):
        return api().ask(text=body.text, context=body.context)

    @router.post('/api/commands')
    def command(body: AskRequest):
        options = {'background': True} if body.background else {}
        context = dict(body.context or {})
        if named_evidence:
            references = named_evidence(body.text)
            if references:
                context['named_projects'] = references
        return output(api().command(body.text, context, **options))

    @router.post('/api/commands/{id}/confirm')
    def confirm_command(id: str, body: CommandConfirm):
        return output(api().confirm_command(id, **body.model_dump()))

    @router.post('/api/commands/{id}/resolve')
    def resolve_command(id: str, selections: list[dict[str, Any]]):
        return output(api().resolve_command(id, selections))

    @router.get('/api/conversation')
    def conversation(scope: str = ''):
        return api().conversation(scope=scope)

    @router.post('/api/conversation')
    def new_conversation(scope: str = ''):
        return api().conversation(new=True, scope=scope)

    @router.get('/api/commands')
    def commands(scope: str | None = None):
        records = [job for job in api().list() if job.get('command')]
        if scope is not None:

            def target(job):
                ctx = job['command'].get('context') or {}
                return ctx.get('object', '') if ctx.get('page') in {'run', 'study-draft'} else ''

            records = [job for job in records if target(job) == scope]
        for job in records:
            response = job['command'].get('response')
            result = job.get('result')
            if response and not (isinstance(result, dict) and result.get('action')):
                job['result'] = {**response, 'output': result}
        return [task_view(api(), job) for job in records]

    @router.post("/api/director/confirm")
    def confirm(body: ConfirmRequest):
        core = api()
        result = core.confirm_contract(body.name, body.contract)
        if body.start:
            result["run_id"] = core.start_run(
                result["path"], run_id=body.name, environment=body.environment, contract_confirmed=True
            )
        return result

    @router.post('/api/discussions')
    def discussion(body: DiscussionTurn):
        return api().discussion(**body.model_dump())

    @router.get('/api/discussions/current')
    def current_discussion(scope: str = ''):
        return api().discussion_current(scope=scope)

    @router.post('/api/discussions/{id}/leave')
    def leave_discussion(id: str):
        return api().leave_discussion(id)

    @router.get('/api/discussions/{id}')
    def read_discussion(id: str):
        return api().discussion(id=id)

    @router.post('/api/discussions/{id}/minutes')
    def draft_minutes(id: str):
        return api().draft_minutes(id)

    @router.post('/api/discussions/{id}/confirm')
    def confirm_minutes(id: str, body: MinutesConfirmation):
        return api().confirm_minutes(id, **body.model_dump())

    return router
