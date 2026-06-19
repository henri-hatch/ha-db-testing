import os
from contextlib import asynccontextmanager
from datetime import datetime

import psycopg
from fastapi import FastAPI
from pydantic import BaseModel


DATABASE_URL = os.environ["DATABASE_URL"]


class ItemCreate(BaseModel):
    value: str


class Item(BaseModel):
    id: int
    value: str
    created_at: datetime


class DatabaseRole(BaseModel):
    role: str


class Database:
    def __init__(self, dsn: str):
        self._dsn = dsn

    def connect(self):
        return psycopg.connect(self._dsn)

    def initialize(self) -> None:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS items (
                        id BIGSERIAL PRIMARY KEY,
                        value TEXT NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """)
            conn.commit()

    def role(self) -> str:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_is_in_recovery()")
                is_replica = cur.fetchone()[0]

        return "replica" if is_replica else "primary"

    def list_items(self) -> list[Item]:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        id,
                        value,
                        created_at
                    FROM items
                    ORDER BY id
                """)

                return [
                    Item(
                        id=row[0],
                        value=row[1],
                        created_at=row[2],
                    )
                    for row in cur.fetchall()
                ]

    def create_item(self, value: str) -> Item:
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO items (value)
                    VALUES (%s)
                    RETURNING id, value, created_at
                    """,
                    (value,),
                )

                row = cur.fetchone()

            conn.commit()

        return Item(
            id=row[0],
            value=row[1],
            created_at=row[2],
        )

@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database(DATABASE_URL)
    db.initialize()

    app.state.db = db

    yield


app = FastAPI(lifespan=lifespan)


################################################################################ Routes


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/db-role", response_model=DatabaseRole)
def db_role():
    return DatabaseRole(
        role=app.state.db.role()
    )


@app.get("/items", response_model=list[Item])
def list_items():
    return app.state.db.list_items()


@app.post("/items", response_model=Item)
def create_item(item: ItemCreate):
    return app.state.db.create_item(item.value)
