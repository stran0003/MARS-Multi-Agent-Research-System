"""Saved charts and axis controls for reports and command results."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


class FigureBody(BaseModel):
    spec: dict[str, Any]


class ScaleBody(BaseModel):
    axis: Literal['x', 'y']
    scale: Literal['linear', 'log']


def routes(api: Callable[[], Any]) -> APIRouter:
    router = APIRouter(prefix='/api')

    @router.get('/figures')
    def listing():
        scoped = api()
        rows = scoped.figures()
        for row in rows:
            if any(prefix in row['title'] for prefix in ('metrics.', 'checks.', 'derived.')):
                try:
                    row['title'] = scoped.figure_data(scoped.figure(row['id']))['title']
                except (OSError, ValueError):
                    pass
        return rows

    @router.post('/figures/prepare')
    def prepare(body: FigureBody):
        return api().figure_data(body.spec)

    @router.post('/figures/axes')
    def axes(data: dict[str, Any]):
        return api().figure_axes(data)

    @router.get('/figures/{id}')
    def detail(id: str):
        try:
            return api().figure(id)
        except FileNotFoundError as error:
            raise HTTPException(404, 'Figure not found') from error

    @router.post('/figures/{id}/scale')
    def scale(id: str, body: ScaleBody):
        scoped = api()
        spec = scoped.figure(id)
        if body.scale == 'log' and not scoped.figure_data(spec).get(body.axis, {}).get('log_allowed'):
            raise ValueError('此轴不可使用对数刻度')
        spec[body.axis] = {**spec.get(body.axis, {}), 'scale': body.scale}
        return scoped.save_figure(spec, id=id)

    return router
