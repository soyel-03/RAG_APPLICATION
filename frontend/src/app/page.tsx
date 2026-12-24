"use client";

import React, { useCallback, useEffect, useState } from "react";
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
  fetchDocumentStatus,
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
  Citation,
  DocumentItem,
  UserProfile,
} from "@/types";
import { AuthScreen } from "@/components/AuthScreen";
import { Sidebar } from "@/components/Sidebar";
import { ChatInterface } from "@/components/ChatInterface";
import { DocumentManager } from "@/components/DocumentManager";
import { SourcePanel } from "@/components/SourcePanel";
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

  const [citations, setCitations] = useState<Citation[]>([]);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [sourcePanelOpen, setSourcePanelOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [appSettings, setAppSettings] = useState<AppSettings | null>(null);

  const [answerStyle, setAnswerStyle] = useState<AnswerStyle>("detailed");
  const [isAsking, setIsAsking] = useState(false);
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
  useEffect(() => {
    const pending = documents.filter(
      (d) => d.processing_status === "uploaded" || d.processing_status === "processing"
    );
    if (pending.length === 0) return;

    const timer = setInterval(async () => {
      try {
        const updates = await Promise.all(pending.map((d) => fetchDocumentStatus(d.id)));
        const byId = new Map(updates.map((u) => [u.id, u]));
        setDocuments((prev) =>
          prev.map((doc) => {
            const u = byId.get(doc.id);
            return u
              ? {
                  ...doc,
                  processing_status: u.processing_status,
                  chunk_count: u.chunk_count,
                  page_count: u.page_count,
                  error_message: u.error_message,
                  updated_at: u.updated_at,
                }
              : doc;
          })
        );
      } catch {
        // ignore transient poll error
      }
    }, 2000);

    return () => clearInterval(timer);
  }, [documents]);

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
    setCitations([]);
    setActiveChatId(null);
    setSelectedDocIds([]);
    setSourcePanelOpen(false);
  };

  const handleSelectChat = async (chatId: string) => {
    setActiveChatId(chatId);
    setChatError(null);
    setMobileSidebarOpen(false);
    try {
      const detail = await fetchChatDetail(chatId);
      const msgs = detail.messages || [];
      setMessages(msgs);
      const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");
      setCitations(lastAssistant?.citations || []);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Failed to load chat");
    }
  };

  const handleNewChat = () => {
    setActiveChatId(null);
    setMessages([]);
    setCitations([]);
    setActiveCitation(null);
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
    setIsAsking(true);
    setChatError(null);

    const tempUserMsg: ChatMessage = {
      id: `temp-${Date.now()}`,
      chat_id: activeChatId || "",
      role: "user",
      content: question,
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    try {
      let currentChatId = activeChatId;
      if (!currentChatId) {
        const created = await createChat(question.slice(0, 60));
        currentChatId = created.id;
        setActiveChatId(currentChatId);
        setChats((prev) => [created, ...prev]);
      }

      const res = await askQuestion({
        chat_id: currentChatId,
        question,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds : undefined,
        answer_style: answerStyle,
      });

      const assistantMsg: ChatMessage = {
        id: res.assistant_message_id,
        chat_id: res.chat_id,
        role: "assistant",
        content: res.answer,
        citations: res.citations,
        created_at: new Date().toISOString(),
      };

      setMessages((prev) => [...prev, assistantMsg]);
      setCitations(res.citations);
      if (res.citations.length > 0) {
        setActiveCitation(res.citations[0]);
        setSourcePanelOpen(true);
      }
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Failed to generate answer");
    } finally {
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
              onSelectCitation={(cite) => {
                setActiveCitation(cite);
                setSourcePanelOpen(true);
              }}
              onToggleSourcePanel={() => setSourcePanelOpen((o) => !o)}
              hasDocuments={documents.length > 0}
              onGoToDocuments={() => setActiveView("documents")}
              geminiConfigured={appSettings ? appSettings.gemini_configured : true}
            />
            <SourcePanel
              citations={citations}
              activeCitation={activeCitation}
              isOpen={sourcePanelOpen}
              onClose={() => setSourcePanelOpen(false)}
              onSelectCitation={setActiveCitation}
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
