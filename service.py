"""Loopback-only by default. One shared secret per trusted deployment."""
import os
import secrets
from typing import Literal
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from archive_pg import connect, init, save, latest, sync, recall
from story import draft, extract_pending, state


@asynccontextmanager
async def lifespan(app):
    if len(os.environ.get('FORGE_TOKEN','')) < 32:
        raise RuntimeError('FORGE_TOKEN requires at least 32 characters')
    with connect() as db:
        init(db)
        db.execute('CREATE TABLE IF NOT EXISTS fm_blind(id text PRIMARY KEY, book text, models text[])')
    yield


app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)


class Request(BaseModel):
    action: Literal['recall','graph','sync','record','draft','blind','reveal','status']
    book: str = Field(min_length=1,max_length=128)
    chapter: int = Field(default=1,ge=1)
    query: str = Field(default='',max_length=2000)
    text: str = Field(default='',max_length=100000)
    brief: str = Field(default='',max_length=40000)


@app.post('/memory')
def handle(req: Request, authorization: str = Header(default='')):
    if not secrets.compare_digest(authorization.encode(), ('Bearer '+os.environ['FORGE_TOKEN']).encode()):
        raise HTTPException(401)
    book = req.book
    with connect() as db:
        if req.action=='status':
            return dict(latest=latest(db,book))
        if req.action=='graph':
            return state(db,book)
        if req.action=='recall':
            return {'hits':recall(db,book,req.query)}
        if req.action=='reveal':
            row = db.execute('SELECT models FROM fm_blind WHERE id=%s AND book=%s',(req.query,book)).fetchone()
            if not row:
                raise HTTPException(404)
            return dict(models=row[0])
        if req.action in ('draft','blind'):
            if not req.brief.strip() or not req.query.strip():
                raise HTTPException(422)
            if req.action=='draft':
                return draft(db,book,req.chapter,req.brief,req.query)
            models,entries = draft(db,book,req.chapter,req.brief,req.query,True)
            ticket = secrets.token_hex(16)
            db.execute('INSERT INTO fm_blind VALUES(%s,%s,%s)',(ticket,book,models))
            return dict(ticket=ticket,entries=entries)
        if req.action=='record':
            save(db,book,req.chapter,req.text)
            db.commit()  # retain saved chapters even when a downstream model fails
        vectors = sync(db,book)
        memories = extract_pending(db,book) if os.getenv('EXTRACT_URL') else None
        return dict(latest=latest(db,book),vectors=vectors,extracted=memories)
