"""Read-only observability routes: process-local counts, gauges, distributions and failure
events. No request content is ever held here; everything resets when the process restarts."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.adapters.inbound.http.dependencies import Deps
from app.adapters.inbound.http.schemas import (
    FailureEventListResponse,
    FailureEventResponse,
    HistogramBucketResponse,
    HistogramSeriesResponse,
    MetricSeriesResponse,
    ObservabilitySummaryResponse,
    QuantileResponse,
)
from app.application.dto.observability import HistogramSeries, MetricSeries, Quantile

observability_router = APIRouter(prefix="/v1/observability")


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _series(s: MetricSeries) -> MetricSeriesResponse:
    return MetricSeriesResponse(name=s.name, labels=dict(s.labels), value=s.value)


def _quantile(q: Quantile) -> QuantileResponse:
    return QuantileResponse(value=q.value, n=q.n, required_n=q.required_n, reason=q.reason)  # type: ignore[arg-type]


def _histogram(h: HistogramSeries) -> HistogramSeriesResponse:
    s = h.summary
    return HistogramSeriesResponse(
        name=h.name,
        labels=dict(h.labels),
        count=s.count,
        sum=s.sum,
        buckets=[HistogramBucketResponse(le=le, count=c) for le, c in s.buckets],
        p50=_quantile(s.p50),
        p95=_quantile(s.p95),
        p99=_quantile(s.p99),
        method=s.method,
    )


@observability_router.get("/summary", response_model=ObservabilitySummaryResponse)
def observability_summary(deps: Deps) -> ObservabilitySummaryResponse:
    s = deps.get_observability.summary()
    return ObservabilitySummaryResponse(
        started_at=_iso(s.started_at),
        uptime_s=round(s.uptime_s, 3),
        counters=[_series(c) for c in s.counters],
        gauges=[_series(g) for g in s.gauges],
        histograms=[_histogram(h) for h in s.histograms],
        internal_errors=s.errors,
    )


@observability_router.get("/events", response_model=FailureEventListResponse)
def observability_events(
    deps: Deps, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> FailureEventListResponse:
    page = deps.get_observability.events(limit)
    return FailureEventListResponse(
        items=[
            FailureEventResponse(
                time=_iso(e.time),
                request_id=e.request_id,
                route=e.route,
                method=e.method,
                status=e.status,
                error_code=e.error_code,
                duration_ms=round(e.duration_ms, 3),
            )
            for e in page.items
        ],
        dropped=page.dropped,
        capacity=page.capacity,
    )
