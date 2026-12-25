"""Local server entrypoint for BoloBetter AI."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("bolobetter.app:app", host="127.0.0.1", port=8000, reload=False)
