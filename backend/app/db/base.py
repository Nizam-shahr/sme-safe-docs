"""Declarative base shared by all SQLAlchemy models."""

from sqlalchemy.orm import DeclarativeBase

# Length of every embedding vector. 768 is the native size of the local model
# (nomic-embed-text) and a size Foundry's text-embedding-3 models can return.
EMBEDDING_DIM = 768


class Base(DeclarativeBase):
    """Base class for SafeDocs tables."""
