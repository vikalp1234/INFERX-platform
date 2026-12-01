import dataclasses

from fastapi import APIRouter

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import BenchmarkRequest, JobListResponse, JobResponse
from app.application.dto.benchmark_job import JobView

benchmark_jobs_router = APIRouter(prefix="/v1")


def _job(view: JobView) -> JobResponse:
    return JobResponse(**dataclasses.asdict(view))


@benchmark_jobs_router.post("/benchmarks/jobs", response_model=JobResponse, status_code=202)
def start_job(body: BenchmarkRequest, deps: Deps) -> JobResponse:
    view = deps.benchmark_jobs.start(
        body.prompt, body.to_config(), body.warmup_runs, body.measured_runs, body.label
    )
    return _job(view)


@benchmark_jobs_router.get("/benchmarks/jobs", response_model=JobListResponse)
def list_jobs(deps: Deps) -> JobListResponse:
    return JobListResponse(items=[_job(v) for v in deps.benchmark_jobs.list()])


@benchmark_jobs_router.get("/benchmarks/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: str, deps: Deps) -> JobResponse:
    return _job(deps.benchmark_jobs.get(job_id))


@benchmark_jobs_router.post("/benchmarks/jobs/{job_id}/cancel", response_model=JobResponse)
def cancel_job(job_id: str, deps: Deps) -> JobResponse:
    return _job(deps.benchmark_jobs.cancel(job_id))
