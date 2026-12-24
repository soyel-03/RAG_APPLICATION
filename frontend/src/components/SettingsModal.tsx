"use client";

import React from "react";
import { CheckCircle2, AlertTriangle, X, Cpu } from "lucide-react";
import { AppSettings } from "@/types";

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  settings: AppSettings | null;
}

export function SettingsModal({ isOpen, onClose, settings }: SettingsModalProps) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-2xl border border-zinc-200 bg-white p-6 shadow-2xl dark:border-zinc-800 dark:bg-zinc-900">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Cpu className="h-5 w-5 text-indigo-500" />
            <h2 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
              System Configuration
            </h2>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {!settings ? (
          <p className="text-sm text-zinc-500">Loading settings from backend...</p>
        ) : (
          <div className="space-y-3 text-sm">
            <div className="flex items-center justify-between rounded-lg bg-zinc-50 px-3 py-2 dark:bg-zinc-800/60">
              <span className="text-zinc-600 dark:text-zinc-400">Gemini API Key</span>
              {settings.gemini_configured ? (
                <span className="flex items-center gap-1 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Configured
                </span>
              ) : (
                <span className="flex items-center gap-1 text-xs font-medium text-amber-600 dark:text-amber-400">
                  <AlertTriangle className="h-3.5 w-3.5" /> Missing
                </span>
              )}
            </div>

            <div className="flex items-center justify-between rounded-lg bg-zinc-50 px-3 py-2 dark:bg-zinc-800/60">
              <span className="text-zinc-600 dark:text-zinc-400">Tesseract OCR</span>
              {settings.tesseract_available ? (
                <span className="flex items-center gap-1 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Available
                </span>
              ) : (
                <span className="flex items-center gap-1 text-xs font-medium text-amber-600 dark:text-amber-400">
                  <AlertTriangle className="h-3.5 w-3.5" /> Not Found
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2 pt-2 text-xs">
              <div className="rounded-lg border border-zinc-200 p-2.5 dark:border-zinc-800">
                <div className="text-zinc-500">Chat Model</div>
                <div className="mt-0.5 font-mono font-medium">{settings.chat_model}</div>
              </div>
              <div className="rounded-lg border border-zinc-200 p-2.5 dark:border-zinc-800">
                <div className="text-zinc-500">Embedding Model</div>
                <div className="mt-0.5 font-mono font-medium">{settings.embedding_model}</div>
              </div>
              <div className="rounded-lg border border-zinc-200 p-2.5 dark:border-zinc-800">
                <div className="text-zinc-500">Chunk Size / Overlap</div>
                <div className="mt-0.5 font-medium">
                  {settings.chunk_size} / {settings.chunk_overlap}
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200 p-2.5 dark:border-zinc-800">
                <div className="text-zinc-500">Max Upload Size</div>
                <div className="mt-0.5 font-medium">{settings.max_upload_size_mb} MB</div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
