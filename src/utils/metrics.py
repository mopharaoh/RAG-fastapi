from prometheus_client import Counter, Histogram , generate_latest, CONTENT_TYPE_LATEST
from fastapi import Request, status, FastAPI , Response
from starlette.middleware.base import BaseHTTPMiddleware
import time 

REQUEST_COUNT = Counter('http_requests_total', 'Total HTTP requests', ['method', 'endpoint', 'status'])
REQUEST_LATENCY = Histogram('http_request_duration_seconds', 'HTTP Request Latency', ['method', 'endpoint'])

class PrometheusMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        
        start_time = time.time()
        response = await call_next(request)
        
        duration = time.time() - start_time
        endpoint = request.url.path

        REQUEST_COUNT.labels(method=request.method, endpoint=endpoint, status=response.status_code).inc()
        REQUEST_LATENCY.labels(method=request.method, endpoint=endpoint).observe(duration)

        return response

def setup_metrics(app: FastAPI):
    """
    Sets up Prometheus metrics for the FastAPI application.
    """
    app.add_middleware(PrometheusMiddleware)
    
    @app.get("/metrics2002m")
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)