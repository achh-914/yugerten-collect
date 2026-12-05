from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator
from uuid import UUID

_current_tenant: ContextVar[UUID | None] = ContextVar("current_tenant", default=None)


def get_current_tenant() -> UUID | None:
    return _current_tenant.get()


def set_current_tenant(tenant_id: UUID) -> None:
    _current_tenant.set(tenant_id)


@contextmanager
def tenant_scope(tenant_id: UUID) -> Iterator[None]:
    token = _current_tenant.set(tenant_id)
    try:
        yield
    finally:
        _current_tenant.reset(token)
