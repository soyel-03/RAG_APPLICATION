export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  workspace_id: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface DocumentStatusItem {
  id: string;
  processing_status: "uploaded" | "processing" | "completed" | "failed";
  chunk_count: number;
  page_count?: number | null;
  error_message?: string | null;
  updated_at: string;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  original_filename: string;
  file_type: string;
  file_size: number;
  processing_status: "uploaded" | "processing" | "completed" | "failed";
  chunk_count: number;
  page_count?: number | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Citation {
  source_number: number;
  chunk_id: string;
  document_id: string;
  filename: string;
  page_number?: number | null;
  chunk_index: number;
  excerpt: string;
  similarity: number;
}

export interface ChatMessage {
  id: string;
  chat_id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  created_at: string;
}

export interface ChatSession {
  id: string;
  workspace_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages?: ChatMessage[];
}

export interface DocumentSummary {
  document_id: string;
  filename: string;
  short_summary: string;
  detailed_summary: string;
  key_points: string[];
  important_concepts: string[];
  conclusions: string[];
  suggested_questions: string[];
}

export interface AppSettings {
  app_name: string;
  version: string;
  chat_model: string;
  embedding_model: string;
  max_upload_size_mb: number;
  chunk_size: number;
  chunk_overlap: number;
  retrieval_top_k: number;
  gemini_configured: boolean;
  tesseract_available: boolean;
}

export type AnswerStyle = "detailed" | "concise" | "academic" | "step-by-step";
