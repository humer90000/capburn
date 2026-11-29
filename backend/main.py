import uvicorn

from backend.api import create_app

app = create_app()


def serve(host="127.0.0.1", port=8000):
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    serve()
