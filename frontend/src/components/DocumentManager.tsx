"use client";

import React, { useRef, useState } from "react";
import {
  FileText,
  Loader2,
  RefreshCw,
  Sparkles,
  Trash2,
  UploadCloud,
  CheckCircle2,
  AlertCircle,
  AlertTriangle,
} from "lucide-react";
import { DocumentItem, DocumentSummary } from "@/types";

interface DocumentManagerProps {
  documents: DocumentItem[];
  selectedDocIds: string[];
  onToggleSelectDoc: (docId: string) => void;
  onUpload: (files: File[]) => Promise<void>;
  onDelete: (docId: string) => Promise<void>;
  onReprocess: (docId: string) => Promise<void>;
  onSummarize: (docId: string) => Promise<DocumentSummary>;
  isUploading: boolean;
  geminiConfigured?: boolean;
}

export function DocumentManager({
  documents,
  selectedDocIds,
  onToggleSelectDoc,
  onUpload,
  onDelete,
  onReprocess,
  onSummarize,
  isUploading,
  geminiConfigured = true,
}: DocumentManagerProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);
  const [summary, setSummary] = useState<DocumentSummary | null>(null);
  const [summarizingId, setSummarizingId] = useState<string | null>(null);
  const [reprocessingId, setReprocessingId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleReprocess = async (docId: string) => {
    setReprocessingId(docId);
    setError(null);
    try {
      await onReprocess(docId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reprocess failed");
    } finally {
      setReprocessingId(null);
    }
  };

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setError(null);
    try {
      await onUpload(Array.from(files));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
  };

  const handleSummarize = async (docId: string) => {
    setSummarizingId(docId);
    setError(null);
    try {
      const res = await onSummarize(docId);
      setSummary(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Summarisation failed");
    } finally {
      setSummarizingId(null);
    }
  };

  const formatBytes = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div>
        <h2 className="text-xl font-semibold text-zinc-900 dark:text-zinc-100">
          My Documents
        </h2>
        <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
          Upload PDF, DOCX, TXT, Markdown, or scanned images (PNG, JPG). Select documents to scope your chat queries.
        </p>
      </div>

      {!geminiConfigured && (
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-300">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            <strong>GEMINI_API_KEY is not configured.</strong> Add your key from{" "}
            <a
              href="https://aistudio.google.com/apikey"
              target="_blank"
              rel="noreferrer"
              className="underline hover:text-amber-950 dark:hover:text-amber-200"
            >
              Google AI Studio
            </a>{" "}
            to <code className="rounded bg-amber-100 px-1 py-0.5 text-xs dark:bg-amber-900/50">documind-ai/backend/.env</code>, restart the backend, then click the refresh icon to index your uploaded documents.
          </span>
        </div>
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Drag & Drop Upload Zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          handleFiles(e.dataTransfer.files);
        }}
        onClick={() => fileInputRef.current?.click()}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition ${
          dragActive
            ? "border-indigo-500 bg-indigo-50/50 dark:bg-indigo-950/20"
            : "border-zinc-300 bg-white hover:border-indigo-400 dark:border-zinc-700 dark:bg-zinc-900/50 dark:hover:border-indigo-500"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg"
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />
        {isUploading ? (
          <Loader2 className="mb-3 h-8 w-8 animate-spin text-indigo-500" />
        ) : (
          <UploadCloud className="mb-3 h-8 w-8 text-indigo-500" />
        )}
        <p className="text-sm font-medium text-zinc-800 dark:text-zinc-200">
          {isUploading ? "Uploading & indexing documents..." : "Click or drag & drop files here"}
        </p>
        <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
          Supports PDF, DOCX, TXT, MD, PNG, JPG, JPEG
        </p>
      </div>

      {/* Document List */}
      <div className="space-y-3">
        {documents.length === 0 ? (
          <div className="rounded-2xl border border-zinc-200 bg-white p-10 text-center text-sm text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/40 dark:text-zinc-400">
            No documents uploaded yet. Upload your first document above to start asking questions.
          </div>
        ) : (
          documents.map((doc) => {
            const isSelected = selectedDocIds.includes(doc.id);
            return (
              <div
                key={doc.id}
                className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-zinc-200 bg-white p-4 transition dark:border-zinc-800 dark:bg-zinc-900/70"
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={isSelected}
                    onChange={() => onToggleSelectDoc(doc.id)}
                    title="Include in chat retrieval filter"
                    className="h-4 w-4 rounded border-zinc-300 text-indigo-600 focus:ring-indigo-500"
                  />
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400">
                    <FileText className="h-5 w-5" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-zinc-900 dark:text-zinc-100">
                        {doc.original_filename}
                      </span>
                      <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-[11px] uppercase text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400">
                        {doc.file_type}
                      </span>
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-3 text-xs text-zinc-500 dark:text-zinc-400">
                      <span>{formatBytes(doc.file_size)}</span>
                      <span>{doc.chunk_count} chunks</span>
                      {doc.page_count && <span>{doc.page_count} pages</span>}
                      {doc.processing_status === "completed" ? (
                        <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Indexed
                        </span>
                      ) : doc.processing_status === "failed" ? (
                        <span className="inline-flex items-center gap-1 text-red-500" title={doc.error_message || ""}>
                          <AlertCircle className="h-3.5 w-3.5" /> Failed
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-amber-500">
                          <Loader2 className="h-3 w-3 animate-spin" />
                          {doc.processing_status === "uploaded" ? "Queued..." : "Processing..."}
                        </span>
                      )}
                    </div>
                    {doc.error_message && (
                      <p className="mt-1 text-xs text-red-500">{doc.error_message}</p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    onClick={() => handleSummarize(doc.id)}
                    disabled={summarizingId === doc.id || doc.processing_status !== "completed"}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1.5 text-xs font-medium text-zinc-700 transition hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
                  >
                    {summarizingId === doc.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5 text-indigo-500" />
                    )}
                    Summarize
                  </button>
                  <button
                    onClick={() => handleReprocess(doc.id)}
                    disabled={reprocessingId === doc.id}
                    aria-label={`Reprocess ${doc.original_filename}`}
                    title="Reprocess document"
                    className="rounded-lg border border-zinc-200 p-1.5 text-zinc-600 transition hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:text-zinc-400 dark:hover:bg-zinc-800"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${reprocessingId === doc.id ? "animate-spin" : ""}`} />
                  </button>
                  {confirmDeleteId === doc.id ? (
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => {
                          setConfirmDeleteId(null);
                          onDelete(doc.id);
                        }}
                        className="rounded-lg bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-500"
                      >
                        Confirm
                      </button>
                      <button
                        onClick={() => setConfirmDeleteId(null)}
                        className="rounded-lg border border-zinc-200 px-2 py-1 text-xs text-zinc-600 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      onClick={() => setConfirmDeleteId(doc.id)}
                      aria-label={`Delete ${doc.original_filename}`}
                      title="Delete document"
                      className="rounded-lg border border-zinc-200 p-1.5 text-zinc-600 transition hover:border-red-300 hover:text-red-500 dark:border-zinc-700 dark:text-zinc-400 dark:hover:bg-zinc-800"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Summary Modal / Card */}
      {summary && (
        <div className="rounded-2xl border border-indigo-200 bg-white p-6 shadow-sm dark:border-indigo-900/60 dark:bg-zinc-900">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
              Summary: {summary.filename}
            </h3>
            <button
              onClick={() => setSummary(null)}
              className="text-xs text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"
            >
              Close
            </button>
          </div>
          <div className="space-y-4 text-sm text-zinc-700 dark:text-zinc-300">
            <div>
              <h4 className="font-semibold text-zinc-900 dark:text-zinc-100">Short Summary</h4>
              <p className="mt-1">{summary.short_summary}</p>
            </div>
            <div>
              <h4 className="font-semibold text-zinc-900 dark:text-zinc-100">Detailed Summary</h4>
              <p className="mt-1 whitespace-pre-line">{summary.detailed_summary}</p>
            </div>
            {summary.key_points.length > 0 && (
              <div>
                <h4 className="font-semibold text-zinc-900 dark:text-zinc-100">Key Points</h4>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {summary.key_points.map((pt, i) => (
                    <li key={i}>{pt}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
