from typing import List, Optional
from sqlalchemy.orm import Session

from app.database.models import ChatMessage, ChatSession, Document, User, Workspace, utc_now


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> Optional[User]:
        return self.db.query(User).filter(User.email == email.lower().strip()).first()

    def get_by_id(self, user_id: str) -> Optional[User]:
        return self.db.query(User).filter(User.id == user_id).first()

    def create_user_with_workspace(
        self, email: str, full_name: str, hashed_password: str
    ) -> tuple[User, Workspace]:
        user = User(
            email=email.lower().strip(),
            full_name=full_name.strip(),
            hashed_password=hashed_password,
        )
        self.db.add(user)
        self.db.flush()

        workspace = Workspace(
            owner_id=user.id,
            name=f"{user.full_name}'s Workspace",
        )
        self.db.add(workspace)
        self.db.commit()
        self.db.refresh(user)
        self.db.refresh(workspace)
        return user, workspace

    def get_primary_workspace(self, user_id: str) -> Optional[Workspace]:
        return (
            self.db.query(Workspace)
            .filter(Workspace.owner_id == user_id)
            .order_by(Workspace.created_at.asc())
            .first()
        )


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, **kwargs) -> Document:
        doc = Document(**kwargs)
        self.db.add(doc)
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def get(self, document_id: str, workspace_id: str) -> Optional[Document]:
        return (
            self.db.query(Document)
            .filter(Document.id == document_id, Document.workspace_id == workspace_id)
            .first()
        )

    def get_by_hash(self, content_hash: str, workspace_id: str) -> Optional[Document]:
        return (
            self.db.query(Document)
            .filter(Document.content_hash == content_hash, Document.workspace_id == workspace_id)
            .first()
        )

    def list_by_workspace(
        self, workspace_id: str, limit: int = 100, offset: int = 0
    ) -> List[Document]:
        return (
            self.db.query(Document)
            .filter(Document.workspace_id == workspace_id)
            .order_by(Document.created_at.desc())
            .offset(max(0, offset))
            .limit(min(max(1, limit), 200))
            .all()
        )

    def update_status(
        self,
        document_id: str,
        status: str,
        chunk_count: Optional[int] = None,
        page_count: Optional[int] = None,
        error_message: Optional[str] = None,
    ) -> Optional[Document]:
        doc = self.db.query(Document).filter(Document.id == document_id).first()
        if not doc:
            return None
        doc.processing_status = status
        if chunk_count is not None:
            doc.chunk_count = chunk_count
        if page_count is not None:
            doc.page_count = page_count
        doc.error_message = error_message
        doc.updated_at = utc_now()
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def delete(self, document_id: str, workspace_id: str) -> bool:
        doc = self.get(document_id, workspace_id)
        if not doc:
            return False
        self.db.delete(doc)
        self.db.commit()
        return True


class ChatRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_chat(self, workspace_id: str, title: str = "New Chat") -> ChatSession:
        chat = ChatSession(workspace_id=workspace_id, title=title)
        self.db.add(chat)
        self.db.commit()
        self.db.refresh(chat)
        return chat

    def get_chat(self, chat_id: str, workspace_id: str) -> Optional[ChatSession]:
        return (
            self.db.query(ChatSession)
            .filter(ChatSession.id == chat_id, ChatSession.workspace_id == workspace_id)
            .first()
        )

    def list_chats(
        self, workspace_id: str, limit: int = 100, offset: int = 0
    ) -> List[ChatSession]:
        return (
            self.db.query(ChatSession)
            .filter(ChatSession.workspace_id == workspace_id)
            .order_by(ChatSession.updated_at.desc())
            .offset(max(0, offset))
            .limit(min(max(1, limit), 200))
            .all()
        )

    def rename_chat(self, chat_id: str, workspace_id: str, title: str) -> Optional[ChatSession]:
        chat = self.get_chat(chat_id, workspace_id)
        if not chat:
            return None
        chat.title = title[:255]
        chat.updated_at = utc_now()
        self.db.commit()
        self.db.refresh(chat)
        return chat

    def delete_chat(self, chat_id: str, workspace_id: str) -> bool:
        chat = self.get_chat(chat_id, workspace_id)
        if not chat:
            return False
        self.db.delete(chat)
        self.db.commit()
        return True

    def add_message(
        self,
        chat_id: str,
        role: str,
        content: str,
        citations_json: Optional[str] = None,
    ) -> ChatMessage:
        msg = ChatMessage(
            chat_id=chat_id,
            role=role,
            content=content,
            citations_json=citations_json,
        )
        self.db.add(msg)
        chat = self.db.query(ChatSession).filter(ChatSession.id == chat_id).first()
        if chat:
            chat.updated_at = utc_now()
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def get_recent_messages(self, chat_id: str, limit: int = 8) -> List[ChatMessage]:
        msgs = (
            self.db.query(ChatMessage)
            .filter(ChatMessage.chat_id == chat_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
            .all()
        )
        return list(reversed(msgs))
