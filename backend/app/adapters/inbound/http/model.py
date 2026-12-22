from fastapi import APIRouter

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import EngineResponse, ModelStatusResponse
from app.application.dto.model_status import ModelStatus

model_router = APIRouter(prefix="/v1")


def _response(status: ModelStatus) -> ModelStatusResponse:
    return ModelStatusResponse(
        loaded=status.loaded,
        state=status.state,
        model_id=status.model_id,
        revision=status.revision,
        control_enabled=status.control_enabled,
        engine=EngineResponse(
            name=status.engine.engine,
            version=status.engine.engine_version,
            capabilities=status.engine.flags(),
            precisions=list(status.engine.precisions),
        ),
    )


@model_router.get("/model", response_model=ModelStatusResponse)
def model_status(deps: Deps) -> ModelStatusResponse:
    return _response(deps.get_model_status.execute())


@model_router.post("/model/load", response_model=ModelStatusResponse)
def load_model(deps: Deps) -> ModelStatusResponse:
    deps.model_control.load()
    return _response(deps.get_model_status.execute())


@model_router.post("/model/unload", response_model=ModelStatusResponse)
def unload_model(deps: Deps) -> ModelStatusResponse:
    deps.model_control.unload()
    return _response(deps.get_model_status.execute())
