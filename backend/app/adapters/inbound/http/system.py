from fastapi import APIRouter

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    SystemProcessResponse,
    SystemResourcesResponse,
    SystemResponse,
)
from app.application.use_cases.get_resource_snapshot import ResourceSnapshot

system_router = APIRouter(prefix="/v1/system")

NOTE = "Point-in-time snapshot; CPU percentages are averaged over a short 0.1 s window."


def snapshot_response(s: ResourceSnapshot) -> SystemResourcesResponse:
    return SystemResourcesResponse(
        taken_at=s.taken_at.isoformat().replace("+00:00", "Z"),
        process=SystemProcessResponse(
            cpu_percent=round(s.process_cpu_percent, 1),
            rss_mb=round(s.process_rss_mb, 1),
            threads=s.process_threads,
        ),
        system=SystemResponse(
            cpu_count=s.cpu_count,
            cpu_percent=round(s.system_cpu_percent, 1),
            ram_total_mb=round(s.ram_total_mb, 1),
            ram_available_mb=round(s.ram_available_mb, 1),
        ),
        gpu=s.gpu,
        provenance="measured",
        note=NOTE,
    )


@system_router.get("/resources", response_model=SystemResourcesResponse)
def system_resources(deps: Deps) -> SystemResourcesResponse:
    """Point-in-time snapshot; a sync handler, so the 0.1 s window runs off the event loop."""
    return snapshot_response(deps.get_resource_snapshot.execute())
