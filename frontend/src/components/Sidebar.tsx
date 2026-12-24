"use client";

import React, { useState } from "react";
import {
  BrainCircuit,
  FileText,
  MessageSquarePlus,
  Moon,
  Pencil,
  Settings,
  Sun,
  Trash2,
  Check,
  X,
  FolderOpen,
  LogOut,
} from "lucide-react";
import { ChatSession, UserProfile } from "@/types";
import { useTheme } from "./ThemeProvider";

interface SidebarProps {
  user: UserProfile;
  chats: ChatSession[];
  activeChatId: string | null;
  activeView: "chat" | "documents";
  onSelectView: (view: "chat" | "documents") => void;
  onNewChat: () => void;
  onSelectChat: (chatId: string) => void;
  onRenameChat: (chatId: string, title: string) => void;
  onDeleteChat: (chatId: string) => void;
  onOpenSettings: () => void;
  onLogout: () => void;
  documentCount: number;
}

export function Sidebar({
  user,
  chats,
  activeChatId,
  activeView,
  onSelectView,
  onNewChat,
  onSelectChat,
  onRenameChat,
  onDeleteChat,
  onOpenSettings,
  onLogout,
  documentCount,
}: SidebarProps) {
  const { theme, toggleTheme } = useTheme();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");

  const startEdit = (chat: ChatSession, e: React.MouseEvent) => {
    e.stopPropagation();
    setEditingId(chat.id);
    setEditTitle(chat.title);
  };

  const saveEdit = (chatId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (editTitle.trim()) {
      onRenameChat(chatId, editTitle.trim());
    }
    setEditingId(null);
  };

  return (
    <aside className="flex h-full w-68 flex-col border-r border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900/90">
      {/* Brand */}
      <div className="flex items-center gap-2.5 border-b border-zinc-200 px-4 py-4 dark:border-zinc-800">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
          <BrainCircuit className="h-5 w-5" />
        </div>
        <div>
          <h1 className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
            DocuMind AI
          </h1>
          <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
            Upload. Understand. Ask.
          </p>
        </div>
      </div>

      {/* Primary Actions */}
      <div className="space-y-1.5 p-3">
        <button
          onClick={() => {
            onSelectView("chat");
            onNewChat();
          }}
          className="flex w-full items-center gap-2.5 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
        >
          <MessageSquarePlus className="h-4 w-4" />
          New Chat
        </button>

        <button
          onClick={() => onSelectView("documents")}
          className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition ${
            activeView === "documents"
              ? "bg-zinc-100 text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100"
              : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800/60"
          }`}
        >
          <span className="flex items-center gap-2.5">
            <FolderOpen className="h-4 w-4" />
            My Documents
          </span>
          <span className="rounded-full bg-zinc-200 px-2 py-0.5 text-xs text-zinc-700 dark:bg-zinc-700 dark:text-zinc-300">
            {documentCount}
          </span>
        </button>
      </div>

      {/* Chat History */}
      <div className="flex-1 overflow-y-auto px-3 py-2">
        <div className="mb-2 px-2 text-xs font-semibold uppercase tracking-wider text-zinc-400 dark:text-zinc-500">
          Chat History
        </div>
        {chats.length === 0 ? (
          <p className="px-2 py-4 text-xs text-zinc-400 dark:text-zinc-500">
            No conversations yet. Start a new chat!
          </p>
        ) : (
          <div className="space-y-1">
            {chats.map((chat) => {
              const isActive = activeView === "chat" && activeChatId === chat.id;
              return (
                <div
                  key={chat.id}
                  onClick={() => {
                    onSelectView("chat");
                    onSelectChat(chat.id);
                  }}
                  className={`group flex cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-sm transition ${
                    isActive
                      ? "bg-zinc-100 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100"
                      : "text-zinc-600 hover:bg-zinc-100/70 dark:text-zinc-400 dark:hover:bg-zinc-800/50"
                  }`}
                >
                  {editingId === chat.id ? (
                    <div className="flex flex-1 items-center gap-1" onClick={(e) => e.stopPropagation()}>
                      <input
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveEdit(chat.id, e as unknown as React.MouseEvent);
                          if (e.key === "Escape") setEditingId(null);
                        }}
                        className="w-full rounded border border-zinc-300 bg-white px-1.5 py-0.5 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                        autoFocus
                      />
                      <button onClick={(e) => saveEdit(chat.id, e)} className="text-emerald-500">
                        <Check className="h-3.5 w-3.5" />
                      </button>
                      <button onClick={() => setEditingId(null)} className="text-zinc-400">
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <span className="flex items-center gap-2 truncate">
                        <FileText className="h-3.5 w-3.5 shrink-0 opacity-60" />
                        <span className="truncate">{chat.title}</span>
                      </span>
                      <div className="hidden items-center gap-1 group-hover:flex">
                        <button
                          onClick={(e) => startEdit(chat, e)}
                          title="Rename chat"
                          className="rounded p-1 text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            onDeleteChat(chat.id);
                          }}
                          title="Delete chat"
                          className="rounded p-1 text-zinc-400 hover:text-red-500"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="border-t border-zinc-200 p-3 dark:border-zinc-800">
        <div className="mb-2 flex items-center justify-between px-1">
          <div className="min-w-0">
            <p className="truncate text-xs font-medium text-zinc-800 dark:text-zinc-200">
              {user.full_name}
            </p>
            <p className="truncate text-[11px] text-zinc-500 dark:text-zinc-400">
              {user.email}
            </p>
          </div>
          <button
            onClick={onLogout}
            title="Sign out"
            className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-red-500 dark:text-zinc-400 dark:hover:bg-zinc-800"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
        <div className="flex items-center justify-between">
          <button
            onClick={onOpenSettings}
            className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800"
          >
            <Settings className="h-4 w-4" />
            Settings
          </button>
          <button
            onClick={toggleTheme}
            title="Toggle theme"
            className="rounded-lg p-1.5 text-zinc-600 transition hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </div>
    </aside>
  );
}
