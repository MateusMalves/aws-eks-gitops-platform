"""OpenTelemetry tracing, no-op unless an OTLP endpoint is configured.

No paid backend: point OTEL_EXPORTER_OTLP_ENDPOINT at any OTLP/HTTP
collector (local Jaeger/Tempo/otel-collector) to enable. Without it the
instrumentation is never installed and overhead is zero.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)
_configured = False


def setup_tracing(app, engine, settings) -> bool:
    global _configured
    endpoint = settings.otel_exporter_otlp_endpoint
    if not endpoint:
        logger.info("tracing disabled (OTEL_EXPORTER_OTLP_ENDPOINT not set)")
        return False
    if _configured:
        return True

    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name})
    )
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)
    if engine is not None:
        SQLAlchemyInstrumentor().instrument(engine=engine)
    RedisInstrumentor().instrument()
    _configured = True
    logger.info("tracing enabled, exporting to %s", endpoint)
    return True
