from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TenantMixin


class Customer(TenantMixin, Base):
    __tablename__ = "customers"

    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # fr | ar | darija | en
    preferred_language: Mapped[str] = mapped_column(
        String(10), nullable=False, default="fr"
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
