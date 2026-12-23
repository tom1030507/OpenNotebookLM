"""Database models."""
from datetime import datetime
from typing import Optional, Dict, Any, List
from sqlalchemy import (
    Column, String, Integer, Text,
    ForeignKey, JSON, Float, Boolean, LargeBinary, Index, CheckConstraint,
    UniqueConstraint, text
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.types import UTCDateTime
from app.utils.time import ordered_utc_now, utc_now

Base = declarative_base()


class Project(Base):
    """Project model."""
    __tablename__ = "projects"
    
    id = Column(String, primary_key=True)
    # Nullable because rows written before ownership existed have no owner to
    # name. A null owner means the API treats the row as belonging to nobody
    # rather than to everybody -- see scripts/assign_owner.py to claim them.
    # The column itself is added to older databases by
    # `db.database.ensure_added_columns`, since create_all only creates tables.
    user_id = Column(String, ForeignKey("users.id"), nullable=True)
    name = Column(String, nullable=False)
    description = Column(Text)
    meta_json = Column(JSON, default={})
    created_at = Column(UTCDateTime, default=func.now())
    updated_at = Column(UTCDateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(UTCDateTime)
    # Chat settings applied to every answer in the project. Null on rows that
    # predate them, which reads as the defaults in ProjectService.get_chat_settings.
    chat_role = Column(String)
    chat_instructions = Column(Text)
    answer_length = Column(String)
    output_language = Column(String, default="auto")
    chat_model = Column(String)
    cover_emoji = Column(String)
    cover_color = Column(String)
    # Generated overview and questions, keyed by source ids and output language.
    # See services.project_overview.
    overview_json = Column(JSON)
    # True while `name` is a placeholder or a generated title. Renaming clears it,
    # so a generated title can never overwrite a name the user chose.
    auto_title = Column(Boolean, default=False)
    watched_folder = Column(Text)
    
    # Relationships
    owner = relationship("User", back_populates="projects")
    documents = relationship("ProjectDocument", back_populates="project", cascade="all, delete-orphan")
    members = relationship(
        "ProjectMember",
        back_populates="project",
        cascade="all, delete-orphan",
    )
    project_tags = relationship(
        "UserProjectTag",
        back_populates="project",
        cascade="all, delete-orphan",
    )
    source_groups = relationship(
        "ProjectSourceGroup",
        back_populates="project",
        cascade="all, delete-orphan",
    )
    conversations = relationship("Conversation", back_populates="project", cascade="all, delete-orphan")
    notes = relationship("Note", back_populates="project", cascade="all, delete-orphan")
    audio_overviews = relationship(
        "AudioOverview",
        back_populates="project",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_projects_user_id", "user_id"),
    )


class GitRepository(Base):
    """Project-scoped remote whose selected Git files become document sources."""
    __tablename__ = "git_repositories"

    id = Column(String, primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    url = Column(Text, nullable=False)
    include_glob = Column(Text, nullable=False, default="**/*")
    exclude_glob = Column(Text, nullable=False, default="")
    head_commit = Column(String(64))
    manifest_json = Column(JSON, nullable=False, default=dict)
    last_synced_at = Column(UTCDateTime)

    __table_args__ = (
        Index("idx_git_repositories_project_id", "project_id"),
        UniqueConstraint("project_id", "url", name="uq_git_repositories_project_url"),
    )


class User(Base):
    """Account used to sign in to the workspace."""
    __tablename__ = "users"

    id = Column(String, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    email = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)  # bcrypt hash, never plain text
    is_active = Column(Boolean, default=True, nullable=False)
    is_admin = Column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )
    # Written into every access token and raised by a password change, which is
    # what makes a signed token revocable before it expires.
    token_version = Column(Integer, default=0, server_default=text("0"), nullable=False)
    created_at = Column(UTCDateTime, default=func.now())
    last_login_at = Column(UTCDateTime)

    # Relationships
    projects = relationship("Project", back_populates="owner")
    documents = relationship("Document", back_populates="owner")
    project_memberships = relationship(
        "ProjectMember",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    project_tags = relationship(
        "UserProjectTag",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    api_keys = relationship(
        "APIKey",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_users_username", "username"),
        Index("idx_users_email", "email"),
    )


class UserProjectTag(Base):
    """A project label visible only to the user who added it."""
    __tablename__ = "user_project_tags"

    user_id = Column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    project_id = Column(
        String,
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tag = Column(String(50), primary_key=True)

    user = relationship("User", back_populates="project_tags")
    project = relationship("Project", back_populates="project_tags")

    __table_args__ = (Index("idx_user_project_tags_project_user", "project_id", "user_id"),)


class APIKey(Base):
    """A hashed personal bearer credential owned by one account."""
    __tablename__ = "api_keys"

    id = Column(String, primary_key=True)
    user_id = Column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = Column(String(100), nullable=False)
    key_hash = Column(String(64), unique=True, nullable=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)
    last_used_at = Column(UTCDateTime)

    user = relationship("User", back_populates="api_keys")

    __table_args__ = (Index("idx_api_keys_user_id", "user_id"),)


class Document(Base):
    """Document model."""
    __tablename__ = "documents"
    
    id = Column(String, primary_key=True)
    # Documents carry their own owner rather than inheriting one through
    # ProjectDocument. A document does not need a project to exist -- in the
    # database this was written against, 25 of 27 documents belonged to no project
    # at all -- so deriving ownership from membership would leave those rows with
    # no answer to "whose is this?".
    user_id = Column(String, ForeignKey("users.id"), nullable=True)
    # A source made from a note can be removed or its note can be deleted
    # without deleting the other record; the service clears this link on note deletion.
    note_id = Column(String, nullable=True)
    title = Column(String, nullable=False)
    source_type = Column(String, nullable=False)  # pdf, office extension, url, youtube, text
    source_url = Column(Text)
    content = Column(Text)  # Full content for reference
    meta_json = Column(JSON, default={})
    status = Column(String, default="queued")  # queued, processing, transcribing, ready, error
    error_message = Column(Text)
    content_hash = Column(String(64))
    last_synced_at = Column(UTCDateTime)
    last_sync_changed = Column(Boolean)
    watch_source_path = Column(Text)
    watch_file_hash = Column(String(64))
    created_at = Column(UTCDateTime, default=func.now())
    updated_at = Column(UTCDateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(UTCDateTime)
    
    # Relationships
    owner = relationship("User", back_populates="documents")
    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")
    projects = relationship("ProjectDocument", back_populates="document", cascade="all, delete-orphan")
    ingestion_jobs = relationship(
        "IngestionJob",
        back_populates="document",
        cascade="all, delete-orphan",
    )
    
    __table_args__ = (
        Index("idx_documents_status", "status"),
        Index("idx_documents_source_type", "source_type"),
        Index("idx_documents_user_id", "user_id"),
        Index("idx_documents_note_id", "note_id"),
    )


class IngestionJob(Base):
    """Durable extraction and indexing work for one document."""
    __tablename__ = "ingestion_jobs"

    id = Column(String, primary_key=True)
    # Terminal rows are durable attempt history. The partial unique index below
    # prevents competing active attempts without discarding that history.
    document_id = Column(
        String,
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_type = Column(String, nullable=False)
    payload_json = Column(JSON, default=dict, nullable=False)
    status = Column(String, default="queued", nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    last_error = Column(JSON)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)
    started_at = Column(UTCDateTime)
    completed_at = Column(UTCDateTime)

    document = relationship("Document", back_populates="ingestion_jobs")

    __table_args__ = (
        Index("idx_ingestion_jobs_status_created", "status", "created_at"),
        Index(
            "uq_ingestion_jobs_active_document",
            "document_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )


class AudioOverview(Base):
    """Durable generation request and transcript for one project overview."""
    __tablename__ = "audio_overviews"

    id = Column(String, primary_key=True)
    project_id = Column(
        String,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Older rows have no requester, so this stays nullable for upgrades.
    user_id = Column(String, ForeignKey("users.id", ondelete="SET NULL"))
    token_count = Column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    status = Column(String, default="queued", nullable=False)
    options_json = Column(JSON, default=dict, nullable=False)
    script_json = Column(JSON, default=list, nullable=False)
    file_path = Column(String)
    duration_seconds = Column(Float)
    error = Column(Text)
    created_at = Column(UTCDateTime, default=ordered_utc_now, nullable=False)
    updated_at = Column(
        UTCDateTime,
        default=ordered_utc_now,
        onupdate=ordered_utc_now,
        nullable=False,
    )
    started_at = Column(UTCDateTime)
    completed_at = Column(UTCDateTime)

    project = relationship("Project", back_populates="audio_overviews")

    __table_args__ = (
        Index("idx_audio_overviews_project_created", "project_id", "created_at"),
        Index("idx_audio_overviews_status_created", "status", "created_at"),
    )


class StudioGeneration(Base):
    """One successful synchronous Studio generation and its provider tokens."""
    __tablename__ = "studio_generations"

    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_count = Column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    created_at = Column(UTCDateTime, default=ordered_utc_now, nullable=False)

    __table_args__ = (
        Index("idx_studio_generations_user_created", "user_id", "created_at"),
    )


class ProjectSourceGroup(Base):
    """A shared named group of sources within one project."""
    __tablename__ = "project_source_groups"

    id = Column(String, primary_key=True)
    project_id = Column(
        String,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name = Column(String(100), nullable=False)

    project = relationship("Project", back_populates="source_groups")
    documents = relationship("ProjectDocument", back_populates="source_group")

    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_project_source_groups_name"),
    )


class ProjectDocument(Base):
    """Many-to-many relationship between projects and documents."""
    __tablename__ = "project_documents"
    
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    document_id = Column(String, ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    # A linked source stays shared when its owner is later removed from the project.
    shared_by_user_id = Column(String)
    source_group_id = Column(
        String,
        ForeignKey("project_source_groups.id", ondelete="SET NULL"),
    )
    added_at = Column(UTCDateTime, default=func.now())
    
    # Relationships
    project = relationship("Project", back_populates="documents")
    document = relationship("Document", back_populates="projects")
    source_group = relationship("ProjectSourceGroup", back_populates="documents")


class ProjectMember(Base):
    """Account role for a project; the owner remains on `Project.user_id`."""
    __tablename__ = "project_members"

    project_id = Column(
        String,
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id = Column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role = Column(String, nullable=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)

    project = relationship("Project", back_populates="members")
    user = relationship("User", back_populates="project_memberships")

    __table_args__ = (
        CheckConstraint(
            "role IN ('viewer', 'editor')",
            name="ck_project_members_role",
        ),
        Index("idx_project_members_user_id", "user_id"),
    )


class Chunk(Base):
    """Document chunk model."""
    __tablename__ = "chunks"
    
    id = Column(String, primary_key=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    text = Column(Text, nullable=False)
    start_offset = Column(Integer)
    end_offset = Column(Integer)
    page_num = Column(Integer)  # For PDFs
    heading_path = Column(Text)  # For URLs (e.g., "h1/h2/h3")
    ts_start = Column(Float)  # For YouTube (timestamp in seconds)
    ts_end = Column(Float)  # For YouTube
    meta_json = Column(JSON, default={})
    created_at = Column(UTCDateTime, default=func.now())
    
    # Relationships
    document = relationship("Document", back_populates="chunks")
    embedding = relationship("Embedding", back_populates="chunk", uselist=False, cascade="all, delete-orphan")
    
    __table_args__ = (
        Index("idx_chunks_document_id", "document_id"),
        Index("idx_chunks_page_num", "page_num"),
    )


class Embedding(Base):
    """Embedding model."""
    __tablename__ = "embeddings"
    
    id = Column(String, primary_key=True)
    chunk_id = Column(String, ForeignKey("chunks.id"), unique=True, nullable=False)
    vector = Column(LargeBinary)  # For SQLite storage
    vector_json = Column(JSON)  # Alternative JSON storage
    model_name = Column(String)
    created_at = Column(UTCDateTime, default=func.now())
    
    # Relationships
    chunk = relationship("Chunk", back_populates="embedding")
    
    __table_args__ = (
        Index("idx_embeddings_chunk_id", "chunk_id"),
    )


class RetrievalIndexEntry(Base):
    """Stable mapping and fallback data for persistent retrieval indexes."""
    __tablename__ = "retrieval_index_entries"

    # sqlite-vec requires an integer primary key. Keeping it in this ordinary
    # table gives a chunk a stable id across updates while the virtual-table row
    # is explicitly deleted and reinserted (vec0 does not support UPSERT).
    id = Column(Integer, primary_key=True, autoincrement=True)
    chunk_id = Column(
        String,
        ForeignKey("chunks.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    document_id = Column(String, nullable=False)
    vector = Column(LargeBinary, nullable=False)
    model_name = Column(String)
    dimension = Column(Integer, nullable=False)
    source_hash = Column(String, nullable=False)
    dense_hash = Column(String)
    lexical_hash = Column(String)
    lexical_text = Column(Text, nullable=False)
    # Canonical text can change while FTS5 is unavailable. Retaining the tokens
    # that produced the actual postings lets recovery issue the required FTS5
    # external-content delete before inserting the new representation.
    indexed_lexical_text = Column(Text)
    searchable = Column(Boolean, default=False, nullable=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        Index("idx_retrieval_index_entries_document", "document_id"),
        Index("idx_retrieval_index_entries_source_hash", "source_hash"),
        # A vec row can temporarily outlive its mapping when the extension is
        # unavailable during deletion. SQLite otherwise reuses the deleted
        # maximum INTEGER PRIMARY KEY, which could attach that orphan vector to
        # an unrelated new chunk and bypass its document partition.
        {"sqlite_autoincrement": True},
    )


class RetrievalIndexFTSTombstone(Base):
    """Deferred FTS posting deletion recorded while FTS5 is unavailable."""
    __tablename__ = "retrieval_index_fts_tombstones"

    entry_id = Column(Integer, primary_key=True)
    document_id = Column(String, nullable=False)
    indexed_lexical_text = Column(Text, nullable=False)
    created_at = Column(UTCDateTime, default=utc_now, nullable=False)

    __table_args__ = (
        Index("idx_retrieval_fts_tombstones_document", "document_id"),
    )


class Conversation(Base):
    """Conversation model."""
    __tablename__ = "conversations"
    
    id = Column(String, primary_key=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False)
    # Null only on conversations created before shared-project access existed.
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"))
    title = Column(String)
    created_at = Column(UTCDateTime, default=func.now())
    updated_at = Column(UTCDateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    project = relationship("Project", back_populates="conversations")
    # New messages have monotonic timestamps, but legacy rows can tie. The id
    # only gives those ties a deterministic fallback; it does not imply time.
    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by=lambda: (Message.created_at, Message.id),
    )
    
    __table_args__ = (
        Index("idx_conversations_project_id", "project_id"),
        Index("idx_conversations_user_id", "user_id"),
    )


class Message(Base):
    """Message model."""
    __tablename__ = "messages"
    
    id = Column(String, primary_key=True)
    conversation_id = Column(String, ForeignKey("conversations.id"), nullable=False)
    role = Column(String, nullable=False)  # user, assistant, system
    text = Column(Text, nullable=False)
    citations_json = Column(JSON, default=[])
    citation_checks_json = Column(JSON, nullable=True)
    used_mode = Column(String)  # local, cloud
    token_count = Column(Integer)
    cost = Column(Float)
    processing_time = Column(Float)
    is_bookmarked = Column(Boolean, default=False)
    tags = Column(JSON, default=[])
    rating = Column(String)  # up, down, or NULL when unrated
    # Python-side and strictly ordered: SQLite's CURRENT_TIMESTAMP has second
    # resolution, while Windows can repeat individual Python clock reads for
    # roughly 15.6 ms. Tied values make `order_by(created_at)` arbitrary,
    # which can scramble the history used to find a follow-up's prior question.
    created_at = Column(UTCDateTime, default=ordered_utc_now)
    
    # Relationships
    conversation = relationship("Conversation", back_populates="messages")
    
    __table_args__ = (
        Index("idx_messages_conversation_id", "conversation_id"),
        Index("idx_messages_role", "role"),
        Index("idx_messages_is_bookmarked", "is_bookmarked"),
    )


class Note(Base):
    """A manual, saved answer, or Studio result kept with a project's sources."""
    __tablename__ = "notes"

    id = Column(String, primary_key=True)
    project_id = Column(String, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False, default="")
    origin = Column(String, nullable=False, default="manual")  # manual, answer, studio
    # Deliberately not a foreign key: the note holds its own copy of the answer,
    # so deleting the conversation must neither take the note with it nor be
    # refused because a note still points at one of its messages.
    source_message_id = Column(String)
    studio_kind = Column(String)
    payload_json = Column(JSON)
    # Python-side so notes saved in quick succession still list in order.
    created_at = Column(UTCDateTime, default=ordered_utc_now, nullable=False)
    updated_at = Column(UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False)
    deleted_at = Column(UTCDateTime)

    project = relationship("Project", back_populates="notes")

    __table_args__ = (
        Index("idx_notes_project_id", "project_id"),
    )


class Citation(Base):
    """Citation model (optional, can also use JSON in Message)."""
    __tablename__ = "citations"
    
    id = Column(String, primary_key=True)
    message_id = Column(String, ForeignKey("messages.id"), nullable=False)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    chunk_id = Column(String, ForeignKey("chunks.id"), nullable=False)
    page_num = Column(Integer)
    url = Column(Text)
    ts_start = Column(Float)
    ts_end = Column(Float)
    char_span_start = Column(Integer)
    char_span_end = Column(Integer)
    created_at = Column(UTCDateTime, default=func.now())
    
    __table_args__ = (
        Index("idx_citations_message_id", "message_id"),
        Index("idx_citations_document_id", "document_id"),
        Index("idx_citations_chunk_id", "chunk_id"),
    )
