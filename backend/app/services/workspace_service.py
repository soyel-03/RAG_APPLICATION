from dataclasses import dataclass
import re

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Workspace

_VALID_WORKSPACE_RE = re.compile(r"^[a-zA-Z0-9_-]{16,64}$")


@dataclass
class WorkspaceContext:
    workspace_id: str


def get_workspace_context(
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
    db: Session = Depends(get_db),
) -> WorkspaceContext:
    """
    Resolve and auto-provision an isolated anonymous visitor workspace
    from the X-Workspace-ID header without requiring user login.
    """
    if not x_workspace_id or not _VALID_WORKSPACE_RE.match(x_workspace_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid X-Workspace-ID header (16-64 alphanumeric/hyphen chars) is required.",
        )

    ws = db.query(Workspace).filter(Workspace.id == x_workspace_id).first()
    if not ws:
        ws = Workspace(id=x_workspace_id, name="Anonymous Workspace")
        db.add(ws)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            ws = db.query(Workspace).filter(Workspace.id == x_workspace_id).first()
            if not ws:
                raise

    return WorkspaceContext(workspace_id=x_workspace_id)
