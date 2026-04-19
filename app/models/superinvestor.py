from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Superinvestor(Base, TimestampMixin):
    __tablename__ = "superinvestors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    cik: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    filings: Mapped[list["ThirteenFFiling"]] = relationship(  # noqa: F821
        back_populates="superinvestor",
        cascade="all, delete-orphan",
    )
