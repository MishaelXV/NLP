from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, Request
from pydantic import BaseModel
from parser import LawIndex, detect


class LawLink(BaseModel):
    law_id: Optional[int] = None
    article: Optional[str] = None
    point_article: Optional[str] = None
    subpoint_article: Optional[str] = None


class LinksResponse(BaseModel):
    links: list[LawLink]


class TextRequest(BaseModel):
    text: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.law_index = LawIndex(Path(__file__).with_name('law_aliases.json'))
    yield


app = FastAPI(title='Law Links Service', version='1.0.0', lifespan=lifespan)


@app.post('/detect', response_model=LinksResponse)
def get_law_links(data: TextRequest, request: Request):
    return {'links': detect(data.text, request.app.state.law_index)}


@app.get('/health')
def health_check():
    return {'status': 'healthy'}


if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=8978)
