"use client";

import React from "react";
import { BookOpen, FileText, X } from "lucide-react";
import { Citation } from "@/types";

interface SourcePanelProps {
  citations: Citation[];
  activeCitation: Citation | null;
  isOpen: boolean;
  onClose: () => void;
  onSelectCitation: (citation: Citation) => void;
}

export function SourcePanel({
  citations,
  activeCitation,
  isOpen,
  onClose,
  onSelectCitation,
}: SourcePanelProps) {
  if (!isOpen) return null;

  return (
    <aside className="fixed inset-y-0 right-0 z-40 flex w-80 flex-col border-l border-zinc-200 bg-white shadow-xl lg:static lg:shadow-none dark:border-zinc-800 dark:bg-zinc-900">
      <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3.5 dark:border-zinc-800">
        <div className="flex items-center gap-2">
          <BookOpen className="h-4 w-4 text-indigo-500" />
          <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            Retrieved Sources ({citations.length})
          </h2>
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          title="Close source panel"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {citations.length === 0 ? (
          <div className="rounded-xl border border-dashed border-zinc-300 p-6 text-center text-xs text-zinc-500 dark:border-zinc-700 dark:text-zinc-400">
            Ask a question about your uploaded documents to inspect the retrieved source passages here.
          </div>
        ) : (
          citations.map((cite) => {
            const isSelected = activeCitation?.chunk_id === cite.chunk_id;
            return (
              <div
                key={cite.chunk_id}
                onClick={() => onSelectCitation(cite)}
                className={`cursor-pointer rounded-xl border p-3.5 transition ${
                  isSelected
                    ? "border-indigo-500 bg-indigo-50/50 dark:border-indigo-500/70 dark:bg-indigo-950/30"
                    : "border-zinc-200 bg-zinc-50/60 hover:border-zinc-300 dark:border-zinc-800 dark:bg-zinc-950/40 dark:hover:border-zinc-700"
                }`}
              >
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 dark:text-indigo-400">
                    <FileText className="h-3.5 w-3.5" />
                    Source {cite.source_number}
                  </span>
                  <div className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
                    {cite.page_number !== null && cite.page_number !== undefined && (
                      <span className="rounded bg-zinc-200 px-1.5 py-0.5 dark:bg-zinc-800">
                        p. {cite.page_number}
                      </span>
                    )}
                    <span className="rounded bg-zinc-200 px-1.5 py-0.5 dark:bg-zinc-800">
                      chunk #{cite.chunk_index}
                    </span>
                  </div>
                </div>
                <p className="mb-2 truncate text-xs font-medium text-zinc-800 dark:text-zinc-200">
                  {cite.filename}
                </p>
                <p className="text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">
                  {cite.excerpt}
                </p>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
