"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Menu } from "lucide-react";
import {
  askQuestion,
  createChat,
  deleteChat,
  deleteDocument,
  fetchChatDetail,
  fetchChats,
  fetchCurrentUser,
  fetchDocuments,
  fetchSettings,
  getStoredToken,
  renameChat,
  reprocessDocument,
  setStoredToken,
  summarizeDocument,
  uploadDocuments,
} from "@/lib/api";
import {
  AnswerStyle,
  AppSettings,
  ChatMessage,
  ChatSession,
  DocumentItem,
  UserProfile,
} from "@/types";
import { AuthScreen } from "@/components/AuthScreen";
import { Sidebar } from "@/components/Sidebar";
import { ChatInterface } from "@/components/ChatInterface";
import { DocumentManager } from "@/components/DocumentManager";
import { SettingsModal } from "@/components/SettingsModal";

export default function HomePage() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authChecking, setAuthChecking] = useState(true);

  const [chats, setChats] = useState<ChatSession[]>([]);
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [activeView, setActiveView] = useState<"chat" | "documents">("chat");

  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [appSettings, setAppSettings] = useState<AppSettings | null>(null);

  const [answerStyle, setAnswerStyle] = useState<AnswerStyle>("detailed");
  const [isAsking, setIsAsking] = useState(false);
  const isSendingRef = useRef(false);
  const [isUploading, setIsUploading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    try {
      const [chatList, docList, settingsData] = await Promise.all([
        fetchChats(),
        fetchDocuments(),
        fetchSettings(),
      ]);
      setChats(chatList);
      setDocuments(docList);
      setAppSettings(settingsData);
    } catch {
      // handled per action
    }
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    fetchCurrentUser()
      .then((profile) => {
        setUser(profile);
        return loadWorkspaceData();
      })
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setAuthChecking(false));
  }, [loadWorkspaceData]);

  // Poll background processing status for any documents in 'uploaded' or 'processing'
  const hasPendingDocs = documents.some(
    (d) => d.processing_status === "uploaded" || d.processing_status === "processing"
  );

  useEffect(() => {
    if (!hasPendingDocs) return;

    const timer = setInterval(async () => {
      try {
        const updatedList = await fetchDocuments();
        setDocuments(updatedList);
      } catch {
        // ignore transient poll error
      }
    }, 2000);

    return () => clearInterval(timer);
  }, [hasPendingDocs]);

  const handleAuthenticated = async (profile: UserProfile) => {
    setUser(profile);
    await loadWorkspaceData();
  };

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
    setChats([]);
    setDocuments([]);
    setMessages([]);
    setActiveChatId(null);
    setSelectedDocIds([]);
  };

  const handleSelectChat = async (chatId: string) => {
    setActiveChatId(chatId);
    setChatError(null);
    setMobileSidebarOpen(false);
    try {
      const detail = await fetchChatDetail(chatId);
      const msgs = detail.messages || [];
      setMessages(msgs);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Failed to load chat");
    }
  };

  const handleNewChat = () => {
    setActiveChatId(null);
    setMessages([]);
    setChatError(null);
    setMobileSidebarOpen(false);
  };

  const handleRenameChat = async (chatId: string, title: string) => {
    const updated = await renameChat(chatId, title);
    setChats((prev) => prev.map((c) => (c.id === chatId ? updated : c)));
  };

  const handleDeleteChat = async (chatId: string) => {
    await deleteChat(chatId);
    setChats((prev) => prev.filter((c) => c.id !== chatId));
    if (activeChatId === chatId) {
      handleNewChat();
    }
  };

  const handleSendMessage = async (question: string) => {
    const trimmed = question.trim();
    if (!trimmed || isSendingRef.current) return;

    isSendingRef.current = true;
    setIsAsking(true);
    setChatError(null);

    const tempId = `temp-${Date.now()}`;
    const tempUserMsg: ChatMessage = {
      id: tempId,
      chat_id: activeChatId || "",
      role: "user",
      content: trimmed,
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      let currentChatId = activeChatId;
      if (!currentChatId) {
        const created = await createChat(trimmed.slice(0, 60));
        currentChatId = created.id;
        setActiveChatId(currentChatId);
        setChats((prev) => [created, ...prev]);
      }

      const res = await askQuestion({
        chat_id: currentChatId,
        question: trimmed,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds : undefined,
        answer_style: answerStyle,
      });

      const persistedUserMsg: ChatMessage = {
        ...tempUserMsg,
        id: res.user_message_id,
        chat_id: res.chat_id,
      };
      const assistantMsg: ChatMessage = {
        id: res.assistant_message_id,
        chat_id: res.chat_id,
        role: "assistant",
        content: res.answer,
        citations: res.citations,
        created_at: new Date().toISOString(),
      };

      setMessages((prev) =>
        prev.map((m) => (m.id === tempId ? persistedUserMsg : m)).concat(assistantMsg)
      );
    } catch (err) {
      // Remove optimistic user message on failure so failed prompts don't linger
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setChatError(err instanceof Error ? err.message : "Failed to generate answer");
    } finally {
      isSendingRef.current = false;
      setIsAsking(false);
    }
  };

  const handleUpload = async (files: File[]) => {
    setIsUploading(true);
    try {
      await uploadDocuments(files);
      const updated = await fetchDocuments();
      setDocuments(updated);
    } finally {
      setIsUploading(false);
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    await deleteDocument(docId);
    setDocuments((prev) => prev.filter((d) => d.id !== docId));
    setSelectedDocIds((prev) => prev.filter((id) => id !== docId));
  };

  const handleReprocessDoc = async (docId: string) => {
    const updated = await reprocessDocument(docId);
    setDocuments((prev) => prev.map((d) => (d.id === docId ? updated : d)));
  };

  const toggleSelectDoc = (docId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  if (authChecking) {
    return (
      <div className="flex h-screen items-center justify-center bg-zinc-50 dark:bg-zinc-950">
        <Loader2 className="h-6 w-6 animate-spin text-indigo-500" />
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="flex h-screen overflow-hidden bg-zinc-50 dark:bg-zinc-950">
      {/* Desktop Sidebar */}
      <div className="hidden md:block">
        <Sidebar
          user={user}
          chats={chats}
          activeChatId={activeChatId}
          activeView={activeView}
          onSelectView={setActiveView}
          onNewChat={handleNewChat}
          onSelectChat={handleSelectChat}
          onRenameChat={handleRenameChat}
          onDeleteChat={handleDeleteChat}
          onOpenSettings={() => setSettingsOpen(true)}
          onLogout={handleLogout}
          documentCount={documents.length}
        />
      </div>

      {/* Mobile Sidebar Drawer */}
      {mobileSidebarOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/50"
            onClick={() => setMobileSidebarOpen(false)}
          />
          <div className="relative z-10 h-full">
            <Sidebar
              user={user}
              chats={chats}
              activeChatId={activeChatId}
              activeView={activeView}
              onSelectView={(v) => {
                setActiveView(v);
                setMobileSidebarOpen(false);
              }}
              onNewChat={handleNewChat}
              onSelectChat={handleSelectChat}
              onRenameChat={handleRenameChat}
              onDeleteChat={handleDeleteChat}
              onOpenSettings={() => setSettingsOpen(true)}
              onLogout={handleLogout}
              documentCount={documents.length}
            />
          </div>
        </div>
      )}

      {/* Main Content */}
      <main className="flex flex-1 flex-col overflow-hidden">
        <div className="flex items-center border-b border-zinc-200 px-4 py-2.5 md:hidden dark:border-zinc-800">
          <button
            onClick={() => setMobileSidebarOpen(true)}
            className="rounded-lg p-1.5 text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="ml-2 text-sm font-semibold">DocuMind AI</span>
        </div>

        {activeView === "documents" ? (
          <div className="flex-1 overflow-y-auto">
            <DocumentManager
              documents={documents}
              selectedDocIds={selectedDocIds}
              onToggleSelectDoc={toggleSelectDoc}
              onUpload={handleUpload}
              onDelete={handleDeleteDoc}
              onReprocess={handleReprocessDoc}
              onSummarize={summarizeDocument}
              isUploading={isUploading}
              geminiConfigured={appSettings ? appSettings.gemini_configured : true}
            />
          </div>
        ) : (
          <div className="flex flex-1 overflow-hidden">
            <ChatInterface
              messages={messages}
              isLoading={isAsking}
              error={chatError}
              answerStyle={answerStyle}
              onChangeAnswerStyle={setAnswerStyle}
              onSendMessage={handleSendMessage}
              hasDocuments={documents.length > 0}
              onGoToDocuments={() => setActiveView("documents")}
              geminiConfigured={appSettings ? appSettings.gemini_configured : true}
            />
          </div>
        )}
      </main>

      <SettingsModal
        isOpen={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        settings={appSettings}
      />
    </div>
  );
}
