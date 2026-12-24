import {
  AnswerStyle,
  AppSettings,
  AuthResponse,
  ChatSession,
  Citation,
  DocumentItem,
  DocumentStatusItem,
  DocumentSummary,
  UserProfile,
} from "@/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const TOKEN_KEY = "documind_auth_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const token = getStoredToken();
  const headers: Record<string, string> = { ...extra };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    if (res.status === 401) {
      setStoredToken(null);
    }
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

export async function registerUser(params: {
  email: string;
  full_name: string;
  password: string;
}): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/api/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  const data = await handleResponse<AuthResponse>(res);
  setStoredToken(data.access_token);
  return data;
}

export async function loginUser(params: {
  email: string;
  password: string;
}): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  const data = await handleResponse<AuthResponse>(res);
  setStoredToken(data.access_token);
  return data;
}

export async function fetchCurrentUser(): Promise<UserProfile> {
  const res = await fetch(`${API_BASE}/api/auth/me`, {
    headers: authHeaders(),
  });
  return handleResponse<UserProfile>(res);
}

export async function fetchSettings(): Promise<AppSettings> {
  const res = await fetch(`${API_BASE}/api/settings`);
  return handleResponse<AppSettings>(res);
}

export async function fetchDocuments(): Promise<DocumentItem[]> {
  const res = await fetch(`${API_BASE}/api/documents`, {
    headers: authHeaders(),
  });
  return handleResponse<DocumentItem[]>(res);
}

export async function fetchDocumentStatus(documentId: string): Promise<DocumentStatusItem> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}/status`, {
    headers: authHeaders(),
  });
  return handleResponse<DocumentStatusItem>(res);
}

export async function uploadDocuments(files: File[]): Promise<{ documents: DocumentItem[]; message: string }> {
  const formData = new FormData();
  files.forEach((f) => formData.append("files", f));
  const res = await fetch(`${API_BASE}/api/documents/upload`, {
    method: "POST",
    headers: authHeaders(),
    body: formData,
  });
  return handleResponse<{ documents: DocumentItem[]; message: string }>(res);
}

export async function deleteDocument(documentId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}`, {
    method: "DELETE",
    headers: authHeaders(),
  });
  await handleResponse(res);
}

export async function reprocessDocument(documentId: string): Promise<DocumentItem> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}/reprocess`, {
    method: "POST",
    headers: authHeaders(),
  });
  return handleResponse<DocumentItem>(res);
}

export async function summarizeDocument(documentId: string): Promise<DocumentSummary> {
  const res = await fetch(`${API_BASE}/api/documents/${documentId}/summarize`, {
    method: "POST",
    headers: authHeaders(),
  });
  return handleResponse<DocumentSummary>(res);
}

export async function fetchChats(): Promise<ChatSession[]> {
  const res = await fetch(`${API_BASE}/api/chats`, {
    headers: authHeaders(),
  });
  return handleResponse<ChatSession[]>(res);
}

export async function createChat(title = "New Chat"): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chats`, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ title }),
  });
  return handleResponse<ChatSession>(res);
}

export async function fetchChatDetail(chatId: string): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chats/${chatId}`, {
    headers: authHeaders(),
  });
  return handleResponse<ChatSession>(res);
}

export async function renameChat(chatId: string, title: string): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chats/${chatId}`, {
    method: "PATCH",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ title }),
  });
  return handleResponse<ChatSession>(res);
}

export async function deleteChat(chatId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chats/${chatId}`, {
    method: "DELETE",
    headers: authHeaders(),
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
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(params),
  });
  return handleResponse(res);
}
