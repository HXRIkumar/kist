"""OpenTelemetry traces: one trace per call, one span per step.

Spans go to Postgres, so the call page can show them without another service, and to any OTLP server named in
OTEL_EXPORTER_OTLP_ENDPOINT. What people said is not put in spans: a trace is read by more people than a call
record is.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

import psycopg
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from psycopg.types.json import Jsonb

from kist.config import database_url

CALL_ID = "kist.call_id"


def tracer() -> trace.Tracer:
    return trace.get_tracer("kist")


class PostgresExporter(SpanExporter):
    """Writes kist's own spans. LiveKit adds dozens per turn, which would bury the ones worth reading."""

    def __init__(self, url: str | None = None) -> None:
        self.url = url or database_url()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        rows = [_row(s) for s in spans if s.instrumentation_scope and s.instrumentation_scope.name == "kist"]
        if not rows:
            return SpanExportResult.SUCCESS
        try:
            with psycopg.connect(self.url, connect_timeout=3) as conn, conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO lender.spans (span_id, trace_id, parent_id, call_id, name, started_at, ended_at, attributes)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (span_id) DO NOTHING",
                    rows,
                )
            return SpanExportResult.SUCCESS
        except psycopg.Error:  # a call must not fail because its trace could not be written
            return SpanExportResult.FAILURE


def _row(s: ReadableSpan) -> tuple[Any, ...]:
    attributes = dict(s.attributes or {})
    return (
        format(s.context.span_id, "016x"),
        format(s.context.trace_id, "032x"),
        format(s.parent.span_id, "016x") if s.parent else None,
        attributes.pop(CALL_ID, None),
        s.name,
        _time(s.start_time),
        _time(s.end_time),
        Jsonb(attributes),
    )


def _time(ns: int | None) -> datetime:
    return datetime.fromtimestamp((ns or 0) / 1e9, UTC)


class _EverySpanKnowsItsCall(BatchSpanProcessor):
    """Copies the call id from a parent to its children."""

    def on_start(self, span: Any, parent_context: Any = None) -> None:
        parent = trace.get_current_span(parent_context)
        call_id = (getattr(parent, "attributes", None) or {}).get(CALL_ID)
        if call_id and CALL_ID not in (span.attributes or {}):
            span.set_attribute(CALL_ID, call_id)


def set_up(url: str | None = None) -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": "kist"}))
    provider.add_span_processor(_EverySpanKnowsItsCall(PostgresExporter(url), schedule_delay_millis=500))
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        with suppress(ImportError):
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    return provider
