from datetime import UTC, datetime
from itertools import count
from typing import Annotated

from fastapi import BackgroundTasks, FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, EmailStr, StringConstraints

from .audit import record_action
from .metrics import ApiMiddleware

app = FastAPI(title="Users API")
app.add_middleware(ApiMiddleware)


@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


class UserData(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    email: EmailStr


class User(UserData):
    id: int


users: dict[int, User] = {}
ids = count(1)


def find_user(user_id: int) -> User:
    if user_id not in users:
        raise HTTPException(404, "User not found")
    return users[user_id]


@app.get("/api/users")
async def list_users() -> list[User]:
    return list(users.values())


@app.get("/api/users/{user_id}")
async def get_user(user_id: int) -> User:
    return find_user(user_id)


@app.post("/api/users", status_code=201)
async def create_user(data: UserData, tasks: BackgroundTasks) -> User:
    user = User(id=next(ids), **data.model_dump())
    users[user.id] = user
    tasks.add_task(record_action, "CREATE", user.id, datetime.now(UTC))
    return user


@app.put("/api/users/{user_id}")
async def update_user(user_id: int, data: UserData, tasks: BackgroundTasks) -> User:
    find_user(user_id)
    user = User(id=user_id, **data.model_dump())
    users[user_id] = user
    tasks.add_task(record_action, "UPDATE", user_id, datetime.now(UTC))
    return user


@app.delete("/api/users/{user_id}", status_code=204)
async def delete_user(user_id: int, tasks: BackgroundTasks) -> None:
    find_user(user_id)
    del users[user_id]
    tasks.add_task(record_action, "DELETE", user_id, datetime.now(UTC))
