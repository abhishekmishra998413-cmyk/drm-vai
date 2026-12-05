'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Session } from '@supabase/supabase-js';
import { supabase } from '@/lib/supabase';
import {
  buildYouTubeSearchUrl,
  exportNotesToPdf,
  filesToAttachments,
  type StudyAttachment,
  type StudyMode,
} from '@/lib/vaiStudyHelper';
import {
  AlertCircle,
  BookOpen,
  BrainCircuit,
  FileDown,
  LogOut,
  Menu,
  MessageSquarePlus,
  Paperclip,
  Send,
  ShieldCheck,
  Sparkles,
  X,
  Youtube,
} from 'lucide-react';

type Chat = { id: string; title: string; updated_at: string };
type Msg = { id?: string; role: 'user' | 'assistant'; content: string };
type ModelOption = { value: string; provider: string; model: string; label: string };

const STUDY_MODES: { value: StudyMode; label: string }[] = [
  { value: 'full', label: 'Full Pack' },
  { value: 'quick', label: 'Quick' },
  { value: 'notes_pdf', label: 'Notes PDF' },
  { value: 'paper', label: 'Paper' },
  { value: 'youtube', label: 'YouTube' },
];

function extractYouTubeQueries(text: string): string[] {
  const lines = String(text || '').split(/\r?\n/);
  const queries: string[] = [];
  const seen = new Set<string>();
  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;
    const match =
      trimmed.match(/(?:youtube(?:\s+search)?(?:\s+query)?|query|search)\s*[:\-–]\s*(.+)$/i) ||
      (trimmed.toLowerCase().includes('youtube') && trimmed.includes('`')
        ? [null, trimmed.match(/`([^`]+)`/)?.[1] || '']
        : null);
    const candidate = (match?.[1] || '')
      .replace(/^[`"'*_-]+|[`"'*_-]+$/g, '')
      .split(/\s*\|\s*|\s+-\s+focus\b/i)[0]
      .trim();
    if (candidate.length >= 4 && candidate.length <= 120) {
      const key = candidate.toLowerCase();
      if (!seen.has(key)) {
        seen.add(key);
        queries.push(candidate);
      }
    }
    if (queries.length >= 10) break;
  }
  return queries;
}

function resolveApiBaseUrl(rawValue: string | undefined): { url: string; error: string } {
  const trimmed = (rawValue ?? '').trim().replace(/\/+$/, '');
  if (!trimmed) {
    return {
      url: '',
      error: 'Backend API URL is not configured. Set NEXT_PUBLIC_API_BASE_URL in your environment.',
    };
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return { url: '', error: 'NEXT_PUBLIC_API_BASE_URL must start with http:// or https://.' };
    }
    return { url: trimmed, error: '' };
  } catch {
    return { url: '', error: 'NEXT_PUBLIC_API_BASE_URL is not a valid URL.' };
  }
}

async function parseJsonPayload(response: Response, fallbackError: string): Promise<Record<string, unknown>> {
  const rawText = await response.text();
  let payload: Record<string, unknown> | null = null;
  if (rawText) {
    try {
      const parsed: unknown = JSON.parse(rawText);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        payload = parsed as Record<string, unknown>;
      }
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    const detail =
      (typeof payload?.detail === 'string' && payload.detail.trim()) ||
      (typeof payload?.message === 'string' && payload.message.trim()) ||
      (typeof payload?.error === 'string' && payload.error.trim()) ||
      (rawText && !rawText.trim().startsWith('<') ? rawText.trim().slice(0, 200) : '') ||
      `${fallbackError} (HTTP ${response.status}).`;
    throw new Error(detail);
  }
  if (!payload) throw new Error('The backend returned an invalid response format.');
  return payload;
}

async function parseApiResponse(response: Response): Promise<{ answer: string; provider: string; model: string }> {
  const payload = await parseJsonPayload(response, 'AI request failed');
  if (typeof payload.answer !== 'string' || !payload.answer.trim()) {
    throw new Error('The backend returned an invalid response format.');
  }
  return {
    answer: payload.answer,
    provider: typeof payload.provider === 'string' ? payload.provider : '',
    model: typeof payload.model === 'string' ? payload.model : '',
  };
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) return err.message;
  return fallback;
}
export default function Home() {
  const [session, setSession] = useState<Session | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [authMode, setAuthMode] = useState<'login' | 'signup'>('login');
  const [authBusy, setAuthBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [chats, setChats] = useState<Chat[]>([]);
  const [activeId, setActiveId] = useState('');
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState('');
  const [mode, setMode] = useState<StudyMode>('full');
  const [attachments, setAttachments] = useState<StudyAttachment[]>([]);
  const [availableModels, setAvailableModels] = useState<ModelOption[]>([]);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [model, setModel] = useState('');
  const [sending, setSending] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const activeIdRef = useRef('');
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const userId = session?.user?.id ?? '';
  const accessToken = session?.access_token ?? '';
  const apiConfig = useMemo(() => resolveApiBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL), []);

  const openChat = useCallback(async (id: string) => {
    if (!supabase) return;
    activeIdRef.current = id;
    setActiveId(id);
    setNotice('');
    try {
      const { data, error } = await supabase
        .from('messages')
        .select('id,role,content')
        .eq('conversation_id', id)
        .order('created_at');
      if (activeIdRef.current !== id) return;
      if (error) {
        setNotice(error.message);
        return;
      }
      setMessages((data || []) as Msg[]);
    } catch (err) {
      if (activeIdRef.current === id) {
        setNotice(getErrorMessage(err, 'Failed to load conversation messages.'));
      }
    }
  }, []);

  const loadChats = useCallback(async () => {
    if (!supabase) return;
    try {
      const { data, error } = await supabase
        .from('conversations')
        .select('id,title,updated_at')
        .order('updated_at', { ascending: false });
      if (error) {
        setNotice(error.message);
        return;
      }
      const list = (data || []) as Chat[];
      setChats(list);
      if (list.length > 0 && !activeIdRef.current) {
        await openChat(list[0].id);
      }
    } catch (err) {
      setNotice(getErrorMessage(err, 'Failed to load conversation history.'));
    }
  }, [openChat]);

  const loadAvailableModels = useCallback(async () => {
    if (!accessToken || !apiConfig.url) {
      setAvailableModels([]);
      setModel('');
      return;
    }
    setModelsLoading(true);
    try {
      const response = await fetch(`${apiConfig.url}/api/models`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      const payload = await parseJsonPayload(response, 'Failed to load configured AI models');
      const list = Array.isArray(payload.models)
        ? (payload.models.filter(
            (item): item is ModelOption =>
              Boolean(item) &&
              typeof item === 'object' &&
              typeof (item as ModelOption).value === 'string' &&
              typeof (item as ModelOption).label === 'string'
          ) as ModelOption[])
        : [];
      setAvailableModels(list);
      if (list.length === 0) {
        setModel('');
        setNotice('No AI provider API keys are configured on the backend.');
      } else {
        setModel((current) => (list.some((m) => m.value === current) ? current : list[0].value));
      }
    } catch (err) {
      setAvailableModels([]);
      setModel('');
      setNotice(getErrorMessage(err, 'Could not fetch configured AI models from backend.'));
    } finally {
      setModelsLoading(false);
    }
  }, [accessToken, apiConfig.url]);

  useEffect(() => {
    if (!supabase) return;
    let mounted = true;
    supabase.auth
      .getSession()
      .then(({ data, error }) => {
        if (!mounted) return;
        if (error) {
          setNotice(error.message);
          return;
        }
        setSession(data.session);
      })
      .catch((err) => {
        if (mounted) {
          setNotice(getErrorMessage(err, 'Could not restore your session.'));
        }
      });

    const { data: listener } = supabase.auth.onAuthStateChange((_event, next) => {
      setSession(next);
    });
    return () => {
      mounted = false;
      listener.subscription.unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (userId) {
      void loadChats();
    } else {
      activeIdRef.current = '';
      setChats([]);
      setActiveId('');
      setMessages([]);
      setAvailableModels([]);
      setModel('');
    }
  }, [userId, loadChats]);

  useEffect(() => {
    if (userId && accessToken && apiConfig.url) {
      void loadAvailableModels();
    }
  }, [userId, accessToken, apiConfig.url, loadAvailableModels]);

  function newChat() {
    activeIdRef.current = '';
    setActiveId('');
    setMessages([]);
    setAttachments([]);
    setNotice('');
  }

  async function handleFileSelect(e: React.ChangeEvent<HTMLInputElement>) {
    try {
      const converted = await filesToAttachments(e.target.files);
      if (converted.length > 0) {
        setAttachments((prev) => [...prev, ...converted].slice(0, 6));
      }
    } catch (err) {
      setNotice(getErrorMessage(err, 'Could not read selected file.'));
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  }

  function removeAttachment(index: number) {
    setAttachments((prev) => prev.filter((_, i) => i !== index));
  }

  async function authenticate(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase || authBusy) return;
    setAuthBusy(true);
    setNotice('');
    try {
      const result =
        authMode === 'signup'
          ? await supabase.auth.signUp({ email: email.trim(), password })
          : await supabase.auth.signInWithPassword({ email: email.trim(), password });
      if (result.error) {
        setNotice(result.error.message);
      } else if (authMode === 'signup' && !result.data.session) {
        setNotice('Account created. Check your email to confirm, then sign in.');
      }
    } catch (err) {
      setNotice(getErrorMessage(err, 'Authentication failed. Please try again.'));
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleSignOut() {
    if (!supabase || authBusy) return;
    setAuthBusy(true);
    setNotice('');
    try {
      const { error } = await supabase.auth.signOut();
      if (error) setNotice(error.message);
    } catch (err) {
      setNotice(getErrorMessage(err, 'Sign out failed. Please try again.'));
    } finally {
      setAuthBusy(false);
    }
  }

  async function sendMessage(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase || !session || sending) return;
    if (!draft.trim() && attachments.length === 0) return;

    if (apiConfig.error) {
      setNotice(apiConfig.error);
      return;
    }

    if (!model || !availableModels.some((m) => m.value === model)) {
      setNotice('No supported AI model is currently available on the backend.');
      return;
    }

    const fileNamesLabel = attachments.map((a) => a.filename).join(', ');
    const userText =
      draft.trim() ||
      `Analyze attached study material (${fileNamesLabel}) and provide weightage, subtopic notes, practice questions, and YouTube lecture queries.`;

    const currentChatId = activeIdRef.current;
    const previousMessages = messages;
    const previousAttachments = attachments;
    const historyForApi = [...previousMessages, { role: 'user' as const, content: userText }];

    setDraft('');
    setAttachments([]);
    setSending(true);
    setNotice('');
    setMessages(historyForApi);

    try {
      const response = await fetch(`${apiConfig.url}/api/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${session.access_token}`,
        },
        body: JSON.stringify({
          model,
          mode,
          attachments: previousAttachments,
          messages: historyForApi.map((m) => ({ role: m.role, content: m.content })),
        }),
      });

      const payload = await parseApiResponse(response);
      const answer = payload.answer;
      const nowIso = new Date().toISOString();
      const firstTitle = userText.slice(0, 55);

      let targetChatId = currentChatId;
      let resolvedTitle = chats.find((c) => c.id === currentChatId)?.title || firstTitle;

      if (!targetChatId) {
        const { data: createdChat, error: createChatError } = await supabase
          .from('conversations')
          .insert({ user_id: session.user.id, title: firstTitle })
          .select('id,title,updated_at')
          .single();
        if (createChatError || !createdChat) {
          throw new Error(createChatError?.message || 'Failed to create conversation.');
        }
        targetChatId = createdChat.id;
        resolvedTitle = createdChat.title;
        activeIdRef.current = targetChatId;
        setActiveId(targetChatId);
      } else {
        const updatePayload: { updated_at: string; title?: string } = { updated_at: nowIso };
        if (previousMessages.length === 0 && resolvedTitle === 'New conversation') {
          updatePayload.title = firstTitle;
          resolvedTitle = firstTitle;
        }
        const { error: updateChatError } = await supabase
          .from('conversations')
          .update(updatePayload)
          .eq('id', targetChatId);
        if (updateChatError) {
          throw new Error(updateChatError.message);
        }
      }

      const { data: savedRows, error: saveMessagesError } = await supabase
        .from('messages')
        .insert([
          {
            conversation_id: targetChatId,
            user_id: session.user.id,
            role: 'user',
            content: userText,
          },
          {
            conversation_id: targetChatId,
            user_id: session.user.id,
            role: 'assistant',
            content: answer,
          },
        ])
        .select('id,role,content');

      if (saveMessagesError || !savedRows) {
        throw new Error(saveMessagesError?.message || 'Failed to save conversation messages.');
      }

      setMessages([...previousMessages, ...(savedRows as Msg[])]);
      setChats((prev) => [
        { id: targetChatId, title: resolvedTitle, updated_at: nowIso },
        ...prev.filter((c) => c.id !== targetChatId),
      ]);
    } catch (err) {
      setMessages(previousMessages);
      setAttachments(previousAttachments);
      setDraft((currentDraft) => (currentDraft.trim() ? currentDraft : userText));
      setNotice(getErrorMessage(err, 'Something went wrong while sending your message.'));
    } finally {
      setSending(false);
    }
  }
  const configured = Boolean(supabase);
  if (!configured) {
    return (
      <main className="min-h-screen grid place-items-center p-6">
        <div className="max-w-lg rounded-2xl border border-white/10 bg-slate-900 p-8">
          <h1 className="text-2xl font-bold">DRM VAI setup required</h1>
          <p className="mt-3 text-slate-300">
            Configure your Supabase URL and anon key in the deployment environment (or <code>frontend/.env.local</code>{' '}
            for local development).
          </p>
        </div>
      </main>
    );
  }

  if (!session) {
    return (
      <main className="min-h-screen flex items-center justify-center p-5">
        <div className="w-full max-w-md rounded-3xl border border-blue-400/20 bg-slate-900/80 p-8 shadow-2xl glow">
          <div className="mb-8 flex items-center gap-3">
            <div className="rounded-xl bg-blue-500/15 p-3 text-blue-300">
              <BrainCircuit size={28} />
            </div>
            <div>
              <div className="text-2xl font-black tracking-wide">
                DRM <span className="text-blue-400">VAI</span>
              </div>
              <div className="text-xs tracking-[.25em] text-slate-400">ACADEMIC INTELLIGENCE</div>
            </div>
          </div>
          <h1 className="text-2xl font-bold">{authMode === 'login' ? 'Welcome back' : 'Create your account'}</h1>
          <p className="mt-2 text-sm text-slate-400">Your learning workspace, saved securely to your account.</p>
          <form onSubmit={authenticate} className="mt-7 space-y-4">
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Email address"
              className="w-full rounded-xl border border-white/10 bg-slate-950 px-4 py-3 outline-none focus:border-blue-400"
            />
            <input
              required
              minLength={6}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password (at least 6 characters)"
              className="w-full rounded-xl border border-white/10 bg-slate-950 px-4 py-3 outline-none focus:border-blue-400"
            />
            <button
              disabled={authBusy}
              className="w-full rounded-xl bg-blue-600 py-3 font-semibold hover:bg-blue-500 disabled:opacity-50"
            >
              {authBusy ? 'Please wait…' : authMode === 'login' ? 'Sign in' : 'Create account'}
            </button>
          </form>
          <button
            type="button"
            onClick={() => {
              setAuthMode(authMode === 'login' ? 'signup' : 'login');
              setNotice('');
            }}
            className="mt-5 w-full text-sm text-blue-300 hover:text-blue-200"
          >
            {authMode === 'login' ? 'New here? Create a free account' : 'Already registered? Sign in'}
          </button>
          {notice && (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-xl border border-amber-400/30 bg-amber-500/10 px-3 py-2.5 text-sm text-amber-200"
            >
              <AlertCircle size={16} className="mt-0.5 shrink-0 text-amber-300" />
              <span className="flex-1">{notice}</span>
            </div>
          )}
          <div className="mt-8 flex items-center gap-2 text-xs text-slate-500">
            <ShieldCheck size={14} /> Account data is protected by database access policies.
          </div>
        </div>
      </main>
    );
  }

  const activeNotice = notice || apiConfig.error;
  const workspaceReady = !apiConfig.error && !modelsLoading && availableModels.length > 0;
  const activeChatTitle = chats.find((c) => c.id === activeId)?.title || 'VAI Study Notes';

  return (
    <main className="flex h-screen overflow-hidden">
      <aside
        className={`${
          sidebarOpen ? 'flex' : 'hidden'
        } w-72 shrink-0 flex-col border-r border-white/10 bg-[#0a1020] p-4 md:flex`}
      >
        <div className="mb-8 flex items-center gap-3 px-2">
          <div className="rounded-xl bg-blue-500/15 p-2 text-blue-300">
            <BrainCircuit />
          </div>
          <div className="font-black tracking-wide">
            DRM <span className="text-blue-400">VAI</span>
            <div className="text-[9px] font-normal tracking-[.25em] text-slate-500">STUDY INTELLIGENCE</div>
          </div>
        </div>
        <button
          type="button"
          onClick={newChat}
          className="flex items-center justify-center gap-2 rounded-xl border border-blue-400/30 bg-blue-500/10 px-3 py-3 text-sm text-blue-200 hover:bg-blue-500/20"
        >
          <MessageSquarePlus size={17} /> New conversation
        </button>
        <div className="mt-7 text-[10px] font-bold tracking-[.2em] text-slate-500">YOUR HISTORY</div>
        <div className="mt-3 flex-1 space-y-1 overflow-y-auto">
          {chats.map((chat) => (
            <button
              type="button"
              key={chat.id}
              onClick={() => openChat(chat.id)}
              className={`w-full truncate rounded-lg px-3 py-2.5 text-left text-sm ${
                activeId === chat.id
                  ? 'bg-blue-500/15 text-blue-200'
                  : 'text-slate-400 hover:bg-white/5 hover:text-white'
              }`}
            >
              {chat.title}
            </button>
          ))}
        </div>
        <div className="border-t border-white/10 pt-4">
          <div className="truncate text-xs text-slate-400">{session.user.email}</div>
          <button
            type="button"
            disabled={authBusy}
            onClick={handleSignOut}
            className="mt-3 flex items-center gap-2 text-sm text-slate-400 hover:text-white disabled:opacity-50"
          >
            <LogOut size={16} /> {authBusy ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
      </aside>
      <section className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 items-center justify-between border-b border-white/10 px-4 md:px-7">
          <div className="flex items-center gap-3">
            <button type="button" className="md:hidden" onClick={() => setSidebarOpen(!sidebarOpen)}>
              <Menu />
            </button>
            <div>
              <div className="font-semibold">VAI Assistant</div>
              <div className={`text-[11px] ${workspaceReady ? 'text-emerald-400' : 'text-amber-400'}`}>
                ●{' '}
                {apiConfig.error
                  ? 'Configuration required'
                  : modelsLoading
                  ? 'Loading models…'
                  : availableModels.length === 0
                  ? 'No models available'
                  : 'Workspace ready'}
              </div>
            </div>
          </div>
          <select
            value={model}
            disabled={modelsLoading || availableModels.length === 0}
            onChange={(e) => setModel(e.target.value)}
            className="max-w-[190px] rounded-lg border border-white/10 bg-slate-900 px-2 py-2 text-xs disabled:opacity-60 sm:max-w-none"
          >
            {modelsLoading ? (
              <option value="">Loading models…</option>
            ) : availableModels.length === 0 ? (
              <option value="">No models configured</option>
            ) : (
              availableModels.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))
            )}
          </select>
        </header>

        {activeNotice && (
          <div
            role="alert"
            className="mx-4 mt-3 flex items-start gap-2 rounded-xl border border-amber-400/30 bg-amber-500/10 px-4 py-2.5 text-sm text-amber-200 md:mx-7"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0 text-amber-300" />
            <span className="flex-1">{activeNotice}</span>
          </div>
        )}

        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-5 md:px-7">
          {messages.length === 0 && (
            <div className="mx-auto mt-10 max-w-2xl rounded-2xl border border-white/10 bg-slate-900/60 p-6 text-slate-300">
              <div className="flex items-center gap-2 text-lg font-semibold text-white">
                <Sparkles className="text-blue-400" size={20} /> SPPU Study Pack & Exam Prep
              </div>
              <p className="mt-2 text-sm text-slate-400">
                Syllabus, assignment, ya PYQ ki photo/PDF/DOCX upload karo—priority weightage, subtopic notes,
                practice paper, aur YouTube lecture queries turant milenge.
              </p>
              <div className="mt-4 flex flex-wrap gap-2 text-xs text-blue-200">
                <span className="inline-flex items-center gap-1 rounded-lg bg-blue-500/10 px-2.5 py-1.5">
                  <BookOpen size={13} /> Weightage & Notes
                </span>
                <span className="inline-flex items-center gap-1 rounded-lg bg-blue-500/10 px-2.5 py-1.5">
                  <FileDown size={13} /> PDF Export
                </span>
                <span className="inline-flex items-center gap-1 rounded-lg bg-blue-500/10 px-2.5 py-1.5">
                  <Youtube size={13} /> YouTube Search Links
                </span>
              </div>
            </div>
          )}

          {messages.map((m, idx) => {
            const ytQueries = m.role === 'assistant' ? extractYouTubeQueries(m.content) : [];
            return (
              <div
                key={m.id || idx}
                className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-3xl rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    m.role === 'user'
                      ? 'bg-blue-600 text-white'
                      : 'border border-white/10 bg-slate-900 text-slate-100'
                  }`}
                >
                  <pre className="whitespace-pre-wrap break-words font-sans">{m.content}</pre>

                  {m.role === 'assistant' && (
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-white/10 pt-2.5">
                      <button
                        type="button"
                        onClick={() => exportNotesToPdf(activeChatTitle, m.content)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-blue-400/30 bg-blue-500/10 px-2.5 py-1 text-xs text-blue-200 hover:bg-blue-500/20"
                      >
                        <FileDown size={13} /> Download PDF
                      </button>

                      {ytQueries.map((q) => (
                        <a
                          key={q}
                          href={buildYouTubeSearchUrl(q)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-lg border border-red-400/30 bg-red-500/10 px-2.5 py-1 text-xs text-red-200 hover:bg-red-500/20"
                        >
                          <Youtube size={13} /> {q}
                        </a>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}

          {sending && (
            <div className="flex justify-start">
              <div className="rounded-2xl border border-white/10 bg-slate-900 px-4 py-3 text-sm text-slate-400">
                Generating study pack…
              </div>
            </div>
          )}
        </div>

        <form onSubmit={sendMessage} className="border-t border-white/10 bg-[#080d1a] px-4 py-3 md:px-7">
          <div className="mb-2 flex flex-wrap items-center gap-1.5">
            {STUDY_MODES.map((item) => (
              <button
                key={item.value}
                type="button"
                onClick={() => setMode(item.value)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                  mode === item.value
                    ? 'bg-blue-600 text-white'
                    : 'border border-white/10 bg-slate-900 text-slate-300 hover:bg-slate-800'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {attachments.length > 0 && (
            <div className="mb-2 flex flex-wrap gap-1.5">
              {attachments.map((att, idx) => (
                <span
                  key={`${att.filename}-${idx}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-blue-400/30 bg-blue-500/10 px-2.5 py-1 text-xs text-blue-200"
                >
                  {att.filename}
                  <button
                    type="button"
                    onClick={() => removeAttachment(idx)}
                    aria-label={`Remove ${att.filename}`}
                    className="hover:text-white"
                  >
                    <X size={12} />
                  </button>
                </span>
              ))}
            </div>
          )}

          <div className="flex items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept="image/*,.pdf,.docx,.txt,.md,.csv"
              onChange={handleFileSelect}
              className="hidden"
            />
            <button
              type="button"
              disabled={sending}
              onClick={() => fileInputRef.current?.click()}
              title="Upload syllabus/assignment photo, PDF, DOCX, or TXT"
              className="rounded-xl border border-white/10 bg-slate-900 p-3 text-slate-300 hover:bg-slate-800 hover:text-white disabled:opacity-50"
            >
              <Paperclip size={18} />
            </button>
            <input
              type="text"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Ask a topic or upload syllabus/assignment photo & file…"
              className="flex-1 rounded-xl border border-white/10 bg-slate-900 px-4 py-3 text-sm outline-none focus:border-blue-400"
            />
            <button
              type="submit"
              disabled={sending || (!draft.trim() && attachments.length === 0)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold hover:bg-blue-500 disabled:opacity-50"
            >
              <Send size={16} /> <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </form>
      </section>
    </main>
  );
}