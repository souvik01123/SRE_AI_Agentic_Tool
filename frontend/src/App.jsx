import { useState, useRef, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const SUGGESTIONS = [
  'How do I fix a CrashLoopBackOff?',
  'Pod is stuck in Pending state',
  'Node is NotReady — how to troubleshoot?',
  'How do I fix OOMKilled pods?',
  'ImagePullBackOff error — what to do?',
  'Service is not reachable inside cluster',
  'PVC stuck in Pending state',
  'High CPU usage on a node',
  'Certificate has expired — recovery steps',
  'Deployment rollout failed',
]

const styles = {
  app: { display: 'flex', flexDirection: 'column', height: '100vh', overflow: 'hidden' },
  header: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '13px 24px', background: '#161b22', borderBottom: '1px solid #21262d', flexShrink: 0 },
  headerLeft: { display: 'flex', alignItems: 'center', gap: 10 },
  logoIcon: { fontSize: 20 },
  logoText: { fontWeight: 700, fontSize: 15, color: '#e2e8f0' },
  headerBadge: { fontSize: 11, color: '#57606a', background: '#21262d', border: '1px solid #30363d', borderRadius: 20, padding: '3px 10px' },
  body: { display: 'flex', flex: 1, overflow: 'hidden' },
  sidebar: { width: 260, minWidth: 260, background: '#161b22', borderRight: '1px solid #21262d', display: 'flex', flexDirection: 'column', overflow: 'hidden' },
  sidebarInner: { display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' },
  sectionTitle: { padding: '14px 16px 8px', fontSize: 11, fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.7px', color: '#57606a', flexShrink: 0 },
  suggestionList: { listStyle: 'none', padding: '0 10px', flex: 1, overflowY: 'auto' },
  suggestionBtn: { width: '100%', textAlign: 'left', background: 'transparent', border: '1px solid transparent', borderRadius: 6, color: '#8b949e', fontSize: 12, lineHeight: 1.5, padding: '7px 10px', cursor: 'pointer', marginBottom: 3, transition: 'background 0.12s, color 0.12s, border-color 0.12s' },
  sidebarFooter: { padding: '12px 16px', borderTop: '1px solid #21262d', flexShrink: 0 },
  contextBadge: { fontSize: 10, fontWeight: 600, color: '#3b82d4', textTransform: 'uppercase', display: 'block', letterSpacing: '0.5px' },
  contextId: { fontSize: 10, color: '#57606a', fontFamily: 'Consolas, monospace' },
  main: { flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', background: '#0f1117' },
  chatHeader: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '13px 24px', borderBottom: '1px solid #21262d', background: '#161b22', flexShrink: 0 },
  chatTitle: { fontSize: 16, fontWeight: 600, color: '#e2e8f0' },
  messages: { flex: 1, overflowY: 'auto', padding: '24px 24px 8px', display: 'flex', flexDirection: 'column', gap: 18 },
  message: (role) => ({ display: 'flex', alignItems: 'flex-start', gap: 12, maxWidth: 820, ...(role === 'user' ? { flexDirection: 'row-reverse', alignSelf: 'flex-end' } : {}) }),
  avatar: { fontSize: 20, flexShrink: 0, marginTop: 2 },
  bubble: (role, error) => ({ background: error ? '#2d1b1b' : role === 'user' ? '#1a3a5c' : '#161b22', border: `1px solid ${error ? '#5a2d2d' : role === 'user' ? '#2d5a8e' : '#21262d'}`, borderRadius: 12, padding: '12px 16px', fontSize: 14, lineHeight: 1.65, color: error ? '#f87171' : '#c9d1d9', maxWidth: 680 }),
  typingBubble: { background: '#161b22', border: '1px solid #21262d', borderRadius: 12, padding: '14px 18px', display: 'flex', alignItems: 'center', gap: 5 },
  inputBar: { display: 'flex', gap: 10, padding: '14px 24px', borderTop: '1px solid #21262d', background: '#161b22', flexShrink: 0 },
  input: { flex: 1, background: '#0f1117', border: '1px solid #30363d', borderRadius: 8, color: '#e2e8f0', fontSize: 14, padding: '10px 14px', outline: 'none' },
  sendBtn: (d) => ({ background: d ? '#21262d' : '#3b82d4', color: d ? '#57606a' : '#fff', border: 'none', borderRadius: 8, fontSize: 14, fontWeight: 600, padding: '10px 22px', cursor: d ? 'not-allowed' : 'pointer', transition: 'background 0.15s', whiteSpace: 'nowrap' }),
}

const css = `
  .sug-btn:hover:not(:disabled){background:#21262d!important;border-color:#30363d!important;color:#e2e8f0!important}
  .sug-btn:disabled{opacity:.4;cursor:not-allowed!important}
  .chat-input:focus{border-color:#3b82d4!important}
  .send-btn:hover:not(:disabled){background:#2563aa!important}
  @keyframes bounce{0%,80%,100%{transform:translateY(0)}40%{transform:translateY(-6px)}}
  .dot{width:7px;height:7px;border-radius:50%;background:#57606a;animation:bounce 1.2s infinite ease-in-out;display:inline-block}
  .dot:nth-child(2){animation-delay:.2s}.dot:nth-child(3){animation-delay:.4s}
  @keyframes blink{0%,100%{opacity:1}50%{opacity:0}}
  .cursor{display:inline-block;width:2px;height:1em;background:#3b82d4;margin-left:2px;vertical-align:text-bottom;animation:blink .9s step-end infinite}
  .source-badge{display:inline-block;background:#1a3a5c;border:1px solid #2d5a8e;border-radius:12px;color:#7dbeff;font-size:11px;padding:2px 9px;margin:2px 3px 2px 0;cursor:default}
`

export default function App() {
  const [messages, setMessages] = useState([{
    role: 'assistant',
    text: `👋 Hi! I'm your **SRE Runbook Assistant**.\n\nAsk me anything about **Kubernetes** or **AKS** — I'll fetch the answer directly from the live runbook repo!`,
  }])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const bottomRef = useRef(null)

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  const send = async (question) => {
    const q = (question || input).trim()
    if (!q || loading) return
    setMessages(prev => [...prev, { role: 'user', text: q }])
    setInput('')
    setLoading(true)
    const sid = Date.now()
    setMessages(prev => [...prev, { role: 'assistant', text: '', streaming: true, sources: [], id: sid }])
    try {
      const es = new EventSource(`/api/ask/stream?q=${encodeURIComponent(q)}`)
      let acc = ''
      es.addEventListener('sources', (e) => {
        try { setMessages(prev => prev.map(m => m.id === sid ? { ...m, sources: JSON.parse(e.data) } : m)) } catch {}
      })
      es.onmessage = (e) => {
        if (e.data === '[DONE]') {
          es.close()
          setLoading(false)
          setMessages(prev => prev.map(m => m.id === sid ? { ...m, streaming: false } : m))
          return
        }
        acc += e.data.replace(/<NL>/g, '\n')
        setMessages(prev => prev.map(m => m.id === sid ? { ...m, text: acc } : m))
      }
      es.onerror = () => {
        es.close()
        setLoading(false)
        setMessages(prev => prev.map(m => m.id === sid
          ? { ...m, text: m.text || '⚠️ Could not reach the backend. Please try again.', error: true, streaming: false }
          : m))
      }
    } catch (err) {
      setLoading(false)
      setMessages(prev => prev.map(m => m.id === sid
        ? { ...m, text: `⚠️ Error: ${err.message}`, error: true, streaming: false }
        : m))
    }
  }

  const newChat = () => {
    setMessages([{
      role: 'assistant',
      text: `👋 New chat started! Ask me anything about Kubernetes or AKS.`,
    }])
  }

  return (
    <div style={styles.app}>
      <style>{css}</style>
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <span style={styles.logoIcon}>🤖</span>
          <span style={styles.logoText}>SRE Runbook Assistant</span>
        </div>
        <span style={styles.headerBadge}>Direct ADO · SRE_RunBook</span>
      </header>
      <div style={styles.body}>
        <aside style={styles.sidebar}>
          <div style={styles.sidebarInner}>
            <div style={styles.sectionTitle}>Suggested Questions</div>
            <ul style={styles.suggestionList}>
              {SUGGESTIONS.map(s => (
                <li key={s}>
                  <button className="sug-btn" style={styles.suggestionBtn} onClick={() => send(s)} disabled={loading}>{s}</button>
                </li>
              ))}
            </ul>
            <div style={styles.sidebarFooter}>
              <span style={styles.contextBadge}>Live Runbooks</span>
              <span style={styles.contextId}>souvik01123/SRE_RunBook</span>
            </div>
          </div>
        </aside>
        <main style={styles.main}>
          <div style={styles.chatHeader}>
            <span style={styles.chatTitle}>Chat</span>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <button onClick={newChat} disabled={loading}
                style={{ background: 'transparent', border: '1px solid #30363d', borderRadius: 6, color: '#8b949e', fontSize: 12, padding: '4px 12px', cursor: loading ? 'not-allowed' : 'pointer' }}>
                + New Chat
              </button>
              <span style={styles.headerBadge}>ADO Live</span>
            </div>
          </div>
          <div style={styles.messages}>
            {messages.map((m, i) => (
              <div key={i} style={styles.message(m.role)}>
                <div style={styles.avatar}>{m.role === 'user' ? '👤' : '🤖'}</div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxWidth: 680 }}>
                  {m.sources && m.sources.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                      {m.sources.map(s => <span key={s.title} className="source-badge">📄 {s.title}</span>)}
                    </div>
                  )}
                  <div className="bubble" style={styles.bubble(m.role, m.error)}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown>
                    {m.streaming && <span className="cursor" />}
                  </div>
                </div>
              </div>
            ))}
            {loading && messages[messages.length - 1]?.streaming !== true && (
              <div style={styles.message('assistant')}>
                <div style={styles.avatar}>🤖</div>
                <div style={styles.typingBubble}><span className="dot" /><span className="dot" /><span className="dot" /></div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
          <form style={styles.inputBar} onSubmit={e => { e.preventDefault(); send() }}>
            <input
              className="chat-input" style={styles.input} type="text"
              placeholder="Ask about Kubernetes, AKS, or your infrastructure…"
              value={input} onChange={e => setInput(e.target.value)} disabled={loading} autoFocus
            />
            <button className="send-btn" type="submit"
              style={styles.sendBtn(loading || !input.trim())}
              disabled={loading || !input.trim()}>
              {loading ? '⏳' : 'Ask →'}
            </button>
          </form>
        </main>
      </div>
    </div>
  )
}


const styles = {
  app: { display: 'flex', flexDirection: 'column', height: '100vh', overflow: 'hidden' },
  header: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '13px 24px', background: '#161b22', borderBottom: '1px solid #21262d', flexShrink: 0 },
  headerLeft: { display: 'flex', alignItems: 'center', gap: 10 },
  logoIcon: { fontSize: 20 },
  logoText: { fontWeight: 700, fontSize: 15, color: '#e2e8f0' },
  headerBadge: { fontSize: 11, color: '#57606a', background: '#21262d', border: '1px solid #30363d', borderRadius: 20, padding: '3px 10px' },
  body: { display: 'flex', flex: 1, overflow: 'hidden' },
  sidebar: { width: 260, minWidth: 260, background: '#161b22', borderRight: '1px solid #21262d', display: 'flex', flexDirection: 'column', overflow: 'hidden' },
  sidebarInner: { display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' },
  sectionTitle: { padding: '14px 16px 8px', fontSize: 11, fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.7px', color: '#57606a', flexShrink: 0 },
  suggestionList: { listStyle: 'none', padding: '0 10px', flex: 1, overflowY: 'auto' },
  suggestionBtn: { width: '100%', textAlign: 'left', background: 'transparent', border: '1px solid transparent', borderRadius: 6, color: '#8b949e', fontSize: 12, lineHeight: 1.5, padding: '7px 10px', cursor: 'pointer', marginBottom: 3, transition: 'background 0.12s, color 0.12s, border-color 0.12s' },
  sidebarFooter: { padding: '12px 16px', borderTop: '1px solid #21262d', flexShrink: 0 },
  contextBadge: { fontSize: 10, fontWeight: 600, color: '#3b82d4', textTransform: 'uppercase', display: 'block', letterSpacing: '0.5px' },
  contextId: { fontSize: 10, color: '#57606a', fontFamily: 'Consolas, monospace' },
  main: { flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', background: '#0f1117' },
  chatHeader: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '13px 24px', borderBottom: '1px solid #21262d', background: '#161b22', flexShrink: 0 },
  chatTitle: { fontSize: 16, fontWeight: 600, color: '#e2e8f0' },
  messages: { flex: 1, overflowY: 'auto', padding: '24px 24px 8px', display: 'flex', flexDirection: 'column', gap: 18 },
  message: (role) => ({ display: 'flex', alignItems: 'flex-start', gap: 12, maxWidth: 820, ...(role === 'user' ? { flexDirection: 'row-reverse', alignSelf: 'flex-end' } : {}) }),
  avatar: { fontSize: 20, flexShrink: 0, marginTop: 2 },
  bubble: (role, error) => ({ background: error ? '#2d1b1b' : role === 'user' ? '#1a3a5c' : '#161b22', border: `1px solid ${error ? '#5a2d2d' : role === 'user' ? '#2d5a8e' : '#21262d'}`, borderRadius: 12, padding: '12px 16px', fontSize: 14, lineHeight: 1.65, color: error ? '#f87171' : '#c9d1d9', maxWidth: 680 }),
  typingBubble: { background: '#161b22', border: '1px solid #21262d', borderRadius: 12, padding: '14px 18px', display: 'flex', alignItems: 'center', gap: 5 },
  inputBar: { display: 'flex', gap: 10, padding: '14px 24px', borderTop: '1px solid #21262d', background: '#161b22', flexShrink: 0 },
  input: { flex: 1, background: '#0f1117', border: '1px solid #30363d', borderRadius: 8, color: '#e2e8f0', fontSize: 14, padding: '10px 14px', outline: 'none' },
  sendBtn: (d) => ({ background: d ? '#21262d' : '#3b82d4', color: d ? '#57606a' : '#fff', border: 'none', borderRadius: 8, fontSize: 14, fontWeight: 600, padding: '10px 22px', cursor: d ? 'not-allowed' : 'pointer', transition: 'background 0.15s', whiteSpace: 'nowrap' }),
}

const css = `
  .sug-btn:hover:not(:disabled){background:#21262d!important;border-color:#30363d!important;color:#e2e8f0!important}
  .sug-btn:disabled{opacity:.4;cursor:not-allowed!important}
  .chat-input:focus{border-color:#3b82d4!important}
  .send-btn:hover:not(:disabled){background:#2563aa!important}
  @keyframes bounce{0%,80%,100%{transform:translateY(0)}40%{transform:translateY(-6px)}}
  .dot{width:7px;height:7px;border-radius:50%;background:#57606a;animation:bounce 1.2s infinite ease-in-out;display:inline-block}
  .dot:nth-child(2){animation-delay:.2s}.dot:nth-child(3){animation-delay:.4s}
  @keyframes blink{0%,100%{opacity:1}50%{opacity:0}}
  .cursor{display:inline-block;width:2px;height:1em;background:#3b82d4;margin-left:2px;vertical-align:text-bottom;animation:blink .9s step-end infinite}
  .source-badge{display:inline-block;background:#1a3a5c;border:1px solid #2d5a8e;border-radius:12px;color:#7dbeff;font-size:11px;padding:2px 9px;margin:2px 3px 2px 0;cursor:default}
`

export default function App() {
  const [messages, setMessages] = useState([{
    role: 'assistant',
    text: `👋 Hi! I'm your **SRE & DevOps Assistant** powered by **RunBookSearch**.\n\nAsk me anything about **Kubernetes** or **AKS** — I'll stream a step-by-step answer from the live runbook knowledge base!`,
  }])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [threadId, setThreadId] = useState(null)   // persists conversation context
  const bottomRef = useRef(null)

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  const send = async (question) => {
    const q = (question || input).trim()
    if (!q || loading) return
    setMessages(prev => [...prev, { role: 'user', text: q }])
    setInput('')
    setLoading(true)
    const sid = Date.now()
    setMessages(prev => [...prev, { role: 'assistant', text: '', streaming: true, sources: [], id: sid }])
    try {
      // Include thread_id if we have one (continues the conversation)
      const params = new URLSearchParams({ q })
      if (threadId) params.set('thread_id', threadId)
      const es = new EventSource(`/api/ask/stream?${params}`)
      let acc = ''

      // First event: server sends the thread_id so we can reuse it
      es.addEventListener('thread_id', (e) => {
        setThreadId(e.data)
      })
      es.addEventListener('sources', (e) => {
        try { setMessages(prev => prev.map(m => m.id === sid ? { ...m, sources: JSON.parse(e.data) } : m)) } catch {}
      })
      es.onmessage = (e) => {
        if (e.data === '[DONE]') {
          es.close()
          setLoading(false)
          setMessages(prev => prev.map(m => m.id === sid ? { ...m, streaming: false } : m))
          return
        }
        acc += e.data.replace(/<NL>/g, '\n')
        setMessages(prev => prev.map(m => m.id === sid ? { ...m, text: acc } : m))
      }
      es.onerror = () => {
        es.close()
        setLoading(false)
        setMessages(prev => prev.map(m => m.id === sid
          ? { ...m, text: m.text || '⚠️ Stream error — could not reach the backend API.\n\nCheck that `/api/ask/stream` is routed to the backend service (not the frontend).', error: true, streaming: false }
          : m))
      }
    } catch (err) {
      setLoading(false)
      setMessages(prev => prev.map(m => m.id === sid ? { ...m, text: `⚠️ Could not reach the assistant: ${err.message}`, error: true, streaming: false } : m))
    }
  }

  const newChat = () => {
    // Optionally DELETE the old thread on the server to free resources
    if (threadId) fetch(`/api/thread/${threadId}`, { method: 'DELETE' }).catch(() => {})
    setThreadId(null)
    setMessages([{
      role: 'assistant',
      text: `👋 New conversation started! Ask me anything about Kubernetes or AKS.`,
    }])
  }

  return (
    <div style={styles.app}>
      <style>{css}</style>
      <header style={styles.header}>
        <div style={styles.headerLeft}>
          <span style={styles.logoIcon}>🤖</span>
          <span style={styles.logoText}>SRE Runbook Assistant</span>
        </div>
        <span style={styles.headerBadge}>gpt-5-mini · IBM Context Studio</span>
      </header>
      <div style={styles.body}>
        <aside style={styles.sidebar}>
          <div style={styles.sidebarInner}>
            <div style={styles.sectionTitle}>Suggested Questions</div>
            <ul style={styles.suggestionList}>
              {SUGGESTIONS.map(s => (
                <li key={s}>
                  <button className="sug-btn" style={styles.suggestionBtn} onClick={() => send(s)} disabled={loading}>{s}</button>
                </li>
              ))}
            </ul>
            <div style={styles.sidebarFooter}>
              <span style={styles.contextBadge}>Context Studio</span>
              <span style={styles.contextId}>ctx_07384ea07ee0</span>
            </div>
          </div>
        </aside>
        <main style={styles.main}>
          <div style={styles.chatHeader}>
            <span style={styles.chatTitle}>Chat</span>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              {threadId && <span style={{ fontSize: 10, color: '#57606a', fontFamily: 'monospace' }}>thread: {threadId.slice(-8)}</span>}
              <button onClick={newChat} disabled={loading}
                style={{ background: 'transparent', border: '1px solid #30363d', borderRadius: 6, color: '#8b949e', fontSize: 12, padding: '4px 12px', cursor: loading ? 'not-allowed' : 'pointer' }}>
                + New Chat
              </button>
              <span style={styles.headerBadge}>RunBookSearch · ADO Live</span>
            </div>
          </div>
          <div style={styles.messages}>
            {messages.map((m, i) => (
              <div key={i} style={styles.message(m.role)}>
                <div style={styles.avatar}>{m.role === 'user' ? '👤' : '🤖'}</div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxWidth: 680 }}>
                  {m.sources && m.sources.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                      {m.sources.map(s => <span key={s.title} className="source-badge">📄 {s.title}</span>)}
                    </div>
                  )}
                  <div className="bubble" style={styles.bubble(m.role, m.error)}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text}</ReactMarkdown>
                    {m.streaming && <span className="cursor" />}
                  </div>
                </div>
              </div>
            ))}
            {loading && messages[messages.length - 1]?.streaming !== true && (
              <div style={styles.message('assistant')}>
                <div style={styles.avatar}>🤖</div>
                <div style={styles.typingBubble}><span className="dot" /><span className="dot" /><span className="dot" /></div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
          <form style={styles.inputBar} onSubmit={e => { e.preventDefault(); send() }}>
            <input
              className="chat-input" style={styles.input} type="text"
              placeholder="Ask about Kubernetes, AKS, or your infrastructure…"
              value={input} onChange={e => setInput(e.target.value)} disabled={loading} autoFocus
            />
            <button className="send-btn" type="submit"
              style={styles.sendBtn(loading || !input.trim())}
              disabled={loading || !input.trim()}>
              {loading ? '⏳' : 'Ask →'}
            </button>
          </form>
        </main>
      </div>
    </div>
  )
}
