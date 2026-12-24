"use client";

import React, { useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import {
  Bot,
  Copy,
  Download,
  Loader2,
  Send,
  Sparkles,
  User,
  Check,
  PanelRightOpen,
  AlertCircle,
  AlertTriangle,
} from "lucide-react";
import { AnswerStyle, ChatMessage, Citation } from "@/types";

const SUGGESTED_QUESTIONS = [
  "Summarise this document.",
  "What are the main points?",
  "Explain the important concepts.",
  "What are the important conclusions?",
];

interface ChatInterfaceProps {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
  answerStyle: AnswerStyle;
  onChangeAnswerStyle: (style: AnswerStyle) => void;
  onSendMessage: (question: string) => Promise<void>;
  onSelectCitation: (citation: Citation) => void;
  onToggleSourcePanel: () => void;
  hasDocuments: boolean;
  onGoToDocuments: () => void;
  geminiConfigured?: boolean;
}

export function ChatInterface({
  messages,
  isLoading,
  error,
  answerStyle,
  onChangeAnswerStyle,
  onSendMessage,
  onSelectCitation,
  onToggleSourcePanel,
  hasDocuments,
  onGoToDocuments,
  geminiConfigured = true,
}: ChatInterfaceProps) {
  const [input, setInput] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = input.trim();
    if (!q || isLoading) return;
    setInput("");
    await onSendMessage(q);
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  const handleCopy = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  const handleExport = () => {
    const md = messages
      .map((m) => `### ${m.role === "user" ? "You" : "DocuMind AI"}\n\n${m.content}\n`)
      .join("\n---\n\n");
    const blob = new Blob([md], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "documind-conversation.md";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="flex h-full flex-1 flex-col">
      {/* Top Bar */}
      <div className="flex items-center justify-between border-b border-zinc-200 px-5 py-3 dark:border-zinc-800">
        <div className="flex items-center gap-3">
          <label className="text-xs font-medium text-zinc-500 dark:text-zinc-400">
            Style:
          </label>
          <select
            value={answerStyle}
            onChange={(e) => onChangeAnswerStyle(e.target.value as AnswerStyle)}
            className="rounded-lg border border-zinc-200 bg-white px-2.5 py-1 text-xs font-medium text-zinc-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300"
          >
            <option value="detailed">Detailed</option>
            <option value="concise">Concise</option>
            <option value="academic">Academic</option>
            <option value="step-by-step">Step-by-step</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          {messages.length > 0 && (
            <button
              onClick={handleExport}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 px-2.5 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
            >
              <Download className="h-3.5 w-3.5" />
              Export
            </button>
          )}
          <button
            onClick={onToggleSourcePanel}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-200 px-2.5 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            <PanelRightOpen className="h-3.5 w-3.5" />
            Sources
          </button>
        </div>
      </div>

      {/* Messages Area */}
      <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
        {!geminiConfigured && (
          <div className="mx-auto mb-5 flex max-w-3xl items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-300">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              <strong>GEMINI_API_KEY is not configured.</strong> Set your key from{" "}
              <a
                href="https://aistudio.google.com/apikey"
                target="_blank"
                rel="noreferrer"
                className="underline hover:text-amber-950 dark:hover:text-amber-200"
              >
                Google AI Studio
              </a>{" "}
              in <code className="rounded bg-amber-100 px-1 py-0.5 dark:bg-amber-900/50">documind-ai/backend/.env</code> and restart the backend to enable embeddings and AI answers.
            </span>
          </div>
        )}
        {messages.length === 0 ? (
          <div className="mx-auto flex max-w-2xl flex-col items-center justify-center py-12 text-center">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-600/10 text-indigo-600 dark:bg-indigo-500/20 dark:text-indigo-400">
              <Sparkles className="h-7 w-7" />
            </div>
            <h2 className="text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
              Ask anything about your documents
            </h2>
            <p className="mt-2 max-w-md text-sm text-zinc-500 dark:text-zinc-400">
              DocuMind AI retrieves the most relevant passages from your indexed documents and generates clear, accurate answers.
            </p>

            {!hasDocuments && (
              <button
                onClick={onGoToDocuments}
                className="mt-5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
              >
                Upload Documents First
              </button>
            )}

            <div className="mt-8 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  onClick={() => onSendMessage(q)}
                  className="rounded-xl border border-zinc-200 bg-white p-3.5 text-left text-xs font-medium text-zinc-700 transition hover:border-indigo-400 hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-300 dark:hover:border-indigo-500"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto max-w-3xl space-y-6">
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex gap-3.5 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                {msg.role === "assistant" && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white">
                    <Bot className="h-4 w-4" />
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    msg.role === "user"
                      ? "bg-indigo-600 text-white"
                      : "border border-zinc-200 bg-white text-zinc-800 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200"
                  }`}
                >
                  {msg.role === "user" ? (
                    <p className="whitespace-pre-wrap">{msg.content}</p>
                  ) : (
                    <div className="prose prose-sm max-w-none dark:prose-invert">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm, remarkMath]}
                        rehypePlugins={[rehypeKatex]}
                      >
                        {msg.content}
                      </ReactMarkdown>
                    </div>
                  )}

                  {msg.role === "assistant" && (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 pt-2 dark:border-zinc-800">
                      <div className="flex flex-wrap gap-1.5">
                        {msg.citations?.map((cite) => (
                          <button
                            key={cite.chunk_id}
                            onClick={() => onSelectCitation(cite)}
                            className="rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 transition hover:bg-indigo-100 dark:bg-indigo-950/60 dark:text-indigo-300 dark:hover:bg-indigo-900/60"
                          >
                            Source {cite.source_number}: {cite.filename}
                            {cite.page_number !== null && cite.page_number !== undefined
                              ? ` (p.${cite.page_number})`
                              : ""}
                          </button>
                        ))}
                      </div>
                      <button
                        onClick={() => handleCopy(msg.id, msg.content)}
                        className="inline-flex items-center gap-1 text-[11px] text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200"
                      >
                        {copiedId === msg.id ? (
                          <>
                            <Check className="h-3 w-3 text-emerald-500" /> Copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-3 w-3" /> Copy
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>

                {msg.role === "user" && (
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-zinc-200 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                    <User className="h-4 w-4" />
                  </div>
                )}
              </div>
            ))}

            {isLoading && (
              <div className="flex items-center gap-3 text-sm text-zinc-500">
                <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                Searching documents and generating grounded answer...
              </div>
            )}

            {error && (
              <div className="flex items-center gap-2 rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Input Box */}
      <form
        onSubmit={handleSubmit}
        className="border-t border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-950"
      >
        <div className="mx-auto flex max-w-3xl items-center gap-2 rounded-2xl border border-zinc-300 bg-zinc-50 px-4 py-2 focus-within:border-indigo-500 dark:border-zinc-700 dark:bg-zinc-900">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question about your uploaded documents..."
            className="flex-1 bg-transparent text-sm text-zinc-900 placeholder-zinc-400 focus:outline-none dark:text-zinc-100"
          />
          <button
            type="submit"
            disabled={!input.trim() || isLoading}
            className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600 text-white transition hover:bg-indigo-500 disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </form>
    </div>
  );
}
