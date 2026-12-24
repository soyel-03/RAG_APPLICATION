import {
  AnswerStyle,
  AppSettings,
  ChatSession,
  Citation,
  DocumentItem,
  DocumentSummary,
} from "@/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed with status ${res.status}`;
    try {
      const data = await res.json();
      if (data.detail) detail = data.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchSettings(): Promise<AppSettings> {
  const res = await fetch(`${API_BASE}/api/settings`);
  return handleResponse<AppSettings>(res);
}

export async function fetchDocuments(): Promise<DocumentItem[]> {
  const res = await fetch(`${API_BASE}/api/documents`);
  return handleResponse<DocumentItem[]>(res);
}

export async function uploadDocuments(files: File[]): Promise<{ documents: DocumentItem[]; message: string }> {
  const formData = new FormData();
  files.forEach((f) => formData.append("files", f));
  const res = await fetch(`${API_BASE}/api/documents/upload`, {
    method: "POST",
    body: formData,
  });
  return handleResponse<{ documents: DocumentItem[]; message: string }>(res);
}

export async function deleteDocument(documentId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}`, {
    method: "DELETE",
  });
  await handleResponse(res);
}

export async function reprocessDocument(documentId: string): Promise<DocumentItem> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}/reprocess`, {
    method: "POST",
  });
  return handleResponse<DocumentItem>(res);
}

export async function summarizeDocument(documentId: string): Promise<DocumentSummary> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}/summarize`, {
    method: "POST",
  });
  return handleResponse<DocumentSummary>(res);
}

export async function fetchChats(): Promise<ChatSession[]> {
  const res = await fetch(`${API_BASE}/api/chats`);
  return handleResponse<ChatSession[]>(res);
}

export async function createChat(title = "New Chat"): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chats`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  return handleResponse<ChatSession>(res);
}

export async function fetchChatDetail(chatId: string): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chats/${chatId}`);
  return handleResponse<ChatSession>(res);
}

export async function renameChat(chatId: string, title: string): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chats/${chatId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  return handleResponse<ChatSession>(res);
}

export async function deleteChat(chatId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chats/${chatId}`, {
    method: "DELETE",
  });
  await handleResponse(res);
}

export async function askQuestion(params: {
  chat_id?: string | null;
  question: string;
  document_ids?: string[];
  answer_style?: AnswerStyle;
}): Promise<{
  chat_id: string;
  user_message_id: string;
  assistant_message_id: string;
  answer: string;
  citations: Citation[];
  search_query: string;
}> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  return handleResponse(res);
}
