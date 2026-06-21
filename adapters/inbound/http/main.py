from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from adapters.inbound.http.routes import router
from core.domain.errors import NotFoundError, ValidationError

app = FastAPI(title="LocalOps API")
app.include_router(router)


@app.exception_handler(NotFoundError)
def handle_not_found(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ValidationError)
def handle_validation_error(request: Request, exc: ValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


if __name__ == "__main__":
    from config_loader import load_config_into_env

    load_config_into_env()

    import uvicorn

    uvicorn.run("adapters.inbound.http.main:app", host="127.0.0.1", port=8000, reload=False)
