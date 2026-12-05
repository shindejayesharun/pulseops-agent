let conversationId = 'conv_' + Math.random().toString(36).substring(2, 14);

// DOM Elements
const sidebar = document.getElementById('sidebar');
const sidebarBackdrop = document.getElementById('sidebar-backdrop');
const mobileMenuBtn = document.getElementById('mobile-menu-btn');
const sidebarCloseBtn = document.getElementById('sidebar-close-btn');

const navLinks = document.querySelectorAll('.nav-link');
const viewPanels = document.querySelectorAll('.view-panel');
const viewTitle = document.getElementById('view-title');
const viewDesc = document.getElementById('view-desc');

const chatLayout = document.getElementById('chat-layout');
const paneBtns = document.querySelectorAll('.pane-btn');
const mobileTraceCount = document.getElementById('mobile-trace-count');
const collapsedTraceCount = document.getElementById('collapsed-trace-count');
const tracesResizer = document.getElementById('traces-resizer');
const tracesDrawer = document.getElementById('traces-drawer');
const tracesCollapseBtn = document.getElementById('traces-collapse-btn');
const tracesExpandBtn = document.getElementById('traces-expand-btn');

const chatMessages = document.getElementById('chat-messages');
const chatForm = document.getElementById('chat-form');
const chatInput = document.getElementById('chat-input');
const sendBtn = document.getElementById('send-btn');
const engineSelect = document.getElementById('engine-select');
const engineBadge = document.getElementById('engine-badge');
const newChatBtn = document.getElementById('new-chat-btn');
const tracesContainer = document.getElementById('traces-stream-container');
const traceCountPill = document.getElementById('trace-count-pill');

const catalogContainer = document.getElementById('catalog-container');
const ticketsContainer = document.getElementById('tickets-container');
const prsContainer = document.getElementById('prs-container');
const lessonsContainer = document.getElementById('lessons-container');
const ticketBadge = document.getElementById('ticket-count-badge');
const prBadge = document.getElementById('pr-count-badge');
const lessonsBadge = document.getElementById('lessons-count-badge');
const lessonFilterBtns = document.querySelectorAll('.filter-btn');
let activeLessonFilter = '';

// Mobile Sidebar Drawer Controls
function openSidebar() {
  sidebar.classList.add('open');
  sidebarBackdrop.classList.add('open');
}

function closeSidebar() {
  sidebar.classList.remove('open');
  sidebarBackdrop.classList.remove('open');
}

if (mobileMenuBtn) mobileMenuBtn.addEventListener('click', openSidebar);
if (sidebarCloseBtn) sidebarCloseBtn.addEventListener('click', closeSidebar);
if (sidebarBackdrop) sidebarBackdrop.addEventListener('click', closeSidebar);

// Resizable & Collapsible Live Telemetry Traces Panel (Desktop)
const TRACES_WIDTH_KEY = 'pulseops_traces_width';
const TRACES_COLLAPSED_KEY = 'pulseops_traces_collapsed';
const DEFAULT_TRACES_WIDTH = 410;
const MIN_TRACES_WIDTH = 260;
const MIN_CHAT_WIDTH = 320;

function clampTracesWidth(width) {
  const layoutWidth = chatLayout ? chatLayout.clientWidth : window.innerWidth;
  const maxAllowed = Math.max(MIN_TRACES_WIDTH, layoutWidth - MIN_CHAT_WIDTH - 10);
  return Math.round(Math.min(Math.max(width, MIN_TRACES_WIDTH), maxAllowed));
}

function applyTracesWidth(width, persist = false) {
  if (!chatLayout) return;
  const clamped = clampTracesWidth(width);
  chatLayout.style.setProperty('--traces-width', `${clamped}px`);
  if (persist) {
    try { localStorage.setItem(TRACES_WIDTH_KEY, String(clamped)); } catch (_) {}
  }
}

function setTracesCollapsed(collapsed, persist = true) {
  if (!chatLayout) return;
  chatLayout.classList.toggle('traces-collapsed', collapsed);
  if (persist) {
    try { localStorage.setItem(TRACES_COLLAPSED_KEY, collapsed ? '1' : '0'); } catch (_) {}
  }
}

// Restore saved width & collapsed state
(function initResizableTraces() {
  try {
    const savedWidth = parseInt(localStorage.getItem(TRACES_WIDTH_KEY) || '', 10);
    if (!Number.isNaN(savedWidth)) {
      applyTracesWidth(savedWidth, false);
    } else {
      applyTracesWidth(DEFAULT_TRACES_WIDTH, false);
    }
    if (localStorage.getItem(TRACES_COLLAPSED_KEY) === '1') {
      setTracesCollapsed(true, false);
    }
  } catch (_) {}
})();

if (tracesCollapseBtn) {
  tracesCollapseBtn.addEventListener('click', () => setTracesCollapsed(true, true));
}
if (tracesExpandBtn) {
  tracesExpandBtn.addEventListener('click', () => setTracesCollapsed(false, true));
}

if (tracesResizer && chatLayout) {
  let isDraggingSplit = false;

  tracesResizer.addEventListener('pointerdown', (e) => {
    if (window.innerWidth <= 1080) return;
    isDraggingSplit = true;
    tracesResizer.classList.add('active');
    document.body.classList.add('resizing-split');
    tracesResizer.setPointerCapture(e.pointerId);
    e.preventDefault();
  });

  tracesResizer.addEventListener('pointermove', (e) => {
    if (!isDraggingSplit) return;
    const rect = chatLayout.getBoundingClientRect();
    const newWidth = rect.right - e.clientX;
    applyTracesWidth(newWidth, false);
  });

  const stopDragging = (e) => {
    if (!isDraggingSplit) return;
    isDraggingSplit = false;
    tracesResizer.classList.remove('active');
    document.body.classList.remove('resizing-split');
    if (tracesDrawer) {
      applyTracesWidth(tracesDrawer.getBoundingClientRect().width, true);
    }
    if (e && tracesResizer.hasPointerCapture && tracesResizer.hasPointerCapture(e.pointerId)) {
      tracesResizer.releasePointerCapture(e.pointerId);
    }
  };

  tracesResizer.addEventListener('pointerup', stopDragging);
  tracesResizer.addEventListener('pointercancel', stopDragging);

  // Double-click handle to reset to default width
  tracesResizer.addEventListener('dblclick', () => {
    applyTracesWidth(DEFAULT_TRACES_WIDTH, true);
  });

  // Keyboard resizing support (ArrowLeft / ArrowRight / Enter to reset)
  tracesResizer.addEventListener('keydown', (e) => {
    const current = tracesDrawer ? tracesDrawer.getBoundingClientRect().width : DEFAULT_TRACES_WIDTH;
    if (e.key === 'ArrowLeft') {
      e.preventDefault();
      applyTracesWidth(current + 24, true);
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      applyTracesWidth(current - 24, true);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      applyTracesWidth(DEFAULT_TRACES_WIDTH, true);
    }
  });
}

window.addEventListener('resize', () => {
  if (window.innerWidth > 1080 && tracesDrawer && !chatLayout.classList.contains('traces-collapsed')) {
    const current = parseInt(chatLayout.style.getPropertyValue('--traces-width') || DEFAULT_TRACES_WIDTH, 10);
    if (!Number.isNaN(current)) applyTracesWidth(current, false);
  }
});

// Responsive Chat vs. Traces Pane Switcher (< 1080px)
paneBtns.forEach(btn => {
  btn.addEventListener('click', () => {
    paneBtns.forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    if (btn.dataset.pane === 'traces') {
      chatLayout.classList.add('show-traces');
    } else {
      chatLayout.classList.remove('show-traces');
    }
  });
});

// Navigation Switching
const viewMeta = {
  'chat-view': { title: 'Operations Agent', desc: 'Autonomous multi-step triage and safe Human-In-The-Loop actions' },
  'services-view': { title: 'Service Catalog', desc: 'Northstar Checkout microservices, SLO targets, and dependency graph' },
  'tickets-view': { title: 'Incident Triage & Drafts', desc: 'Active platform incidents and local drafts generated by PulseOps' },
  'prs-view': { title: 'Pull Request Review Center', desc: 'Autonomous risk classification and architectural impact assessments' },
  'lessons-view': { title: 'Episodic Learned Memory', desc: 'Self-correction rules distilled from errors and operator feedback' },
};

navLinks.forEach(link => {
  link.addEventListener('click', () => {
    const target = link.dataset.view;
    navLinks.forEach(l => l.classList.remove('active'));
    viewPanels.forEach(p => p.classList.remove('active'));

    link.classList.add('active');
    document.getElementById(target).classList.add('active');

    viewTitle.textContent = viewMeta[target].title;
    viewDesc.textContent = viewMeta[target].desc;

    closeSidebar();

    if (target === 'services-view') loadServices();
    if (target === 'tickets-view') loadTickets();
    if (target === 'prs-view') loadPRs();
    if (target === 'lessons-view') loadLessons();
  });
});

function getSelectedEngine() {
  const val = engineSelect.value;
  if (val.startsWith('live:')) {
    return { mode: 'live', provider: val.split(':')[1] };
  }
  if (val === 'live') {
    return { mode: 'live', provider: 'openai' };
  }
  return { mode: 'mock', provider: 'openai' };
}

function updateEngineBadge() {
  const { mode, provider } = getSelectedEngine();
  if (mode === 'live') {
    engineBadge.className = 'engine-badge badge-live';
    if (provider === 'groq') {
      engineBadge.textContent = 'Live Groq (gpt-oss-120b)';
    } else if (provider === 'grok') {
      engineBadge.textContent = 'Live xAI (grok-beta)';
    } else {
      engineBadge.textContent = 'Live OpenAI (gpt-4o)';
    }
  } else {
    engineBadge.className = 'engine-badge badge-mock';
    engineBadge.textContent = 'Mock Planner (0 Cost)';
  }
}

// Engine Select
engineSelect.addEventListener('change', updateEngineBadge);

// Sync engine select with backend /api/health on startup
fetch('/api/health')
  .then(r => r.json())
  .then(h => {
    if (h.llm_mode === 'live') {
      const targetVal = `live:${h.llm_provider || 'openai'}`;
      if ([...engineSelect.options].some(o => o.value === targetVal)) {
        engineSelect.value = targetVal;
      }
    } else {
      engineSelect.value = 'mock';
    }
    updateEngineBadge();
  })
  .catch(() => {});

// New Chat
newChatBtn.addEventListener('click', () => {
  conversationId = 'conv_' + Math.random().toString(36).substring(2, 14);
  chatMessages.innerHTML = `
    <div class="message assistant-msg">
      <div class="msg-header">⚡ PulseOps Agent</div>
      <div class="msg-body">Started fresh operational session. How can I assist?</div>
    </div>
  `;
  tracesContainer.innerHTML = '<div class="empty-state">No tool calls executed in this turn.</div>';
  traceCountPill.textContent = '0 steps';
  if (mobileTraceCount) mobileTraceCount.textContent = '0';
  if (collapsedTraceCount) collapsedTraceCount.textContent = '0';
});

// Quick Chips
document.querySelectorAll('.chip').forEach(chip => {
  chip.addEventListener('click', () => {
    chatInput.value = chip.dataset.prompt;
    chatForm.dispatchEvent(new Event('submit'));
  });
});

let isSending = false;

// SSE Streaming / Chat Form Submit
chatForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (isSending) return;
  const text = chatInput.value.trim();
  if (!text) return;

  isSending = true;
  sendBtn.disabled = true;
  sendBtn.textContent = 'Running...';

  appendUserMessage(text);
  chatInput.value = '';

  const assistantMsg = appendAssistantPlaceholder();
  const msgBody = assistantMsg.querySelector('.msg-body');
  const engine = getSelectedEngine();
  let receivedDone = false;
  let lastTurnResult = null;

  try {
    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        conversation_id: conversationId,
        message: text,
        mode: engine.mode,
        provider: engine.provider
      })
    });

    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop(); // retain incomplete trailing frame

      for (const frame of frames) {
        if (!frame.trim()) continue;
        let eventType = 'message';
        const dataLines = [];
        for (const rawLine of frame.split(/\r?\n/)) {
          if (rawLine.startsWith('event:')) {
            eventType = rawLine.slice(6).trim();
          } else if (rawLine.startsWith('data:')) {
            dataLines.push(rawLine.slice(5).trim());
          }
        }
        if (dataLines.length > 0) {
          try {
            const payload = JSON.parse(dataLines.join('\n'));
            if (eventType === 'done') {
              receivedDone = true;
              lastTurnResult = payload;
            }
            handleStreamEvent(eventType, payload, assistantMsg, msgBody);
          } catch (parseErr) {
            console.warn('SSE frame parse warning:', parseErr);
          }
        }
      }
    }

    if (!receivedDone) {
      // If stream closed before 'done' frame was parsed cleanly, fall back once
      throw new Error('Incomplete SSE stream');
    }

    await refreshTraces(lastTurnResult);
    refreshHeaderCounts();

  } catch (err) {
    if (!receivedDone) {
      try {
        const fallbackRes = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            conversation_id: conversationId,
            message: text,
            mode: engine.mode,
            provider: engine.provider
          })
        });
        if (!fallbackRes.ok) {
          throw new Error(`HTTP ${fallbackRes.status}`);
        }
        const data = await fallbackRes.json();
        lastTurnResult = data;
        finalizeAssistantMessage(assistantMsg, msgBody, data);
        await refreshTraces(lastTurnResult);
        refreshHeaderCounts();
      } catch (fallbackErr) {
        msgBody.innerHTML = `<span style="color:var(--accent-red)">Error: ${escapeHtml(fallbackErr.message)}</span>`;
      }
    }
  } finally {
    isSending = false;
    sendBtn.disabled = false;
    sendBtn.textContent = 'Send';
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }
});

function handleStreamEvent(eventType, data, assistantMsg, msgBody) {
  if (eventType === 'memory_recall') {
    addMemoryTraceCard('recall', data.lessons || []);
  } else if (eventType === 'tool_start') {
    addLiveTraceCard(data.step, data.tool_name, data.args, data.transport);
    msgBody.innerHTML = `<em>Calling tool <strong>${escapeHtml(data.tool_name)}</strong>${data.transport === 'mcp' ? ' via MCP' : ''}...</em>`;
    chatMessages.scrollTop = chatMessages.scrollHeight;
  } else if (eventType === 'tool_end') {
    updateLiveTraceCard(data.step, data.tool_name, data.ok, data.latency_ms);
  } else if (eventType === 'lesson_learned') {
    addMemoryTraceCard('learned', data.lessons || []);
  } else if (eventType === 'done') {
    finalizeAssistantMessage(assistantMsg, msgBody, data);
  }
}

function finalizeAssistantMessage(assistantMsg, msgBody, data) {
  msgBody.innerHTML = formatMarkdown(data.response);

  const recalled = data.recalled_lessons || [];
  const captured = data.captured_lessons || [];

  // Remove any stale badges/feedback if re-rendering
  assistantMsg.querySelectorAll('.msg-learning-badges, .msg-feedback-bar').forEach(el => el.remove());

  if (recalled.length > 0 || captured.length > 0) {
    const badgesDiv = document.createElement('div');
    badgesDiv.className = 'msg-learning-badges';
    if (recalled.length > 0) {
      badgesDiv.innerHTML += `<span class="learning-pill learning-pill-recall" title="${escapeHtml(recalled.map(l => l.rule).join(' | '))}">🧠 Used ${recalled.length} learned rule${recalled.length > 1 ? 's' : ''}</span>`;
    }
    if (captured.length > 0) {
      badgesDiv.innerHTML += `<span class="learning-pill learning-pill-captured" title="${escapeHtml(captured.map(l => l.rule).join(' | '))}">✨ Self-learned ${captured.length} new lesson (${escapeHtml(captured[0].id)})</span>`;
    }
    assistantMsg.appendChild(badgesDiv);
  }

  // Interactive 👍 / 👎 + Correction Feedback Bar
  const fbBar = document.createElement('div');
  fbBar.className = 'msg-feedback-bar';
  const recalledIds = recalled.map(l => l.id);

  const upBtn = document.createElement('button');
  upBtn.type = 'button';
  upBtn.className = 'fb-btn';
  upBtn.textContent = '👍 Helpful';

  const downBtn = document.createElement('button');
  downBtn.type = 'button';
  downBtn.className = 'fb-btn';
  downBtn.textContent = '👎 Needs Fix';

  const statusNote = document.createElement('span');
  statusNote.className = 'fb-status-note';

  fbBar.appendChild(upBtn);
  fbBar.appendChild(downBtn);
  fbBar.appendChild(statusNote);
  assistantMsg.appendChild(fbBar);

  upBtn.addEventListener('click', async () => {
    upBtn.disabled = true;
    downBtn.disabled = true;
    upBtn.classList.add('selected-up');
    try {
      await fetch('/api/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversation_id: data.conversation_id || conversationId,
          run_id: data.run_id,
          rating: 'up',
          recalled_lesson_ids: recalledIds
        })
      });
      statusNote.textContent = recalledIds.length ? 'Thanks! Reinforced recalled lessons.' : 'Thanks for the feedback!';
      refreshHeaderCounts();
    } catch (_) {
      statusNote.textContent = 'Feedback saved locally.';
    }
  });

  downBtn.addEventListener('click', () => {
    if (fbBar.querySelector('.fb-correction-box')) return;
    downBtn.classList.add('selected-down');

    const box = document.createElement('div');
    box.className = 'fb-correction-box';
    box.innerHTML = `
      <input type="text" class="text-input fb-note-input" placeholder="Tell PulseOps what it should do next time (e.g., Always call get_service('payment-gateway') for payments-gw)..." />
      <div class="fb-correction-row">
        <select class="select-pill fb-tool-select">
          <option value="">Optional: Preferred Tool</option>
          <option value="get_service">get_service</option>
          <option value="search_docs">search_docs</option>
          <option value="list_open_prs">list_open_prs</option>
          <option value="get_pr">get_pr</option>
          <option value="list_tickets">list_tickets</option>
          <option value="create_ticket_draft">create_ticket_draft</option>
          <option value="summarize_pr">summarize_pr</option>
        </select>
        <button type="button" class="btn btn-primary fb-submit-btn">Teach Agent</button>
      </div>
    `;
    fbBar.appendChild(box);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    const noteInput = box.querySelector('.fb-note-input');
    const toolSelect = box.querySelector('.fb-tool-select');
    const submitBtn = box.querySelector('.fb-submit-btn');

    submitBtn.addEventListener('click', async () => {
      const note = noteInput.value.trim();
      const expectedTool = toolSelect.value || null;
      if (!note && !expectedTool) return;
      submitBtn.disabled = true;
      submitBtn.textContent = 'Saving...';
      try {
        const res = await fetch('/api/feedback', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            conversation_id: data.conversation_id || conversationId,
            run_id: data.run_id,
            rating: 'down',
            correction_note: note || null,
            expected_tool: expectedTool
          })
        });
        const payload = await res.json();
        if (!res.ok) {
          statusNote.style.color = 'var(--accent-red)';
          statusNote.textContent = payload.detail || 'Correction rejected by safety policy.';
          submitBtn.disabled = false;
          submitBtn.textContent = 'Teach Agent';
          return;
        }
        box.remove();
        upBtn.disabled = true;
        downBtn.disabled = true;
        statusNote.style.color = 'var(--accent-green)';
        statusNote.textContent = payload.message || 'Lesson learned!';
        refreshHeaderCounts();
      } catch (e) {
        statusNote.style.color = 'var(--accent-red)';
        statusNote.textContent = 'Failed to save correction.';
        submitBtn.disabled = false;
        submitBtn.textContent = 'Teach Agent';
      }
    });
  });

  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendUserMessage(text) {
  const div = document.createElement('div');
  div.className = 'message user-msg';
  div.innerHTML = `<div class="msg-body">${formatMarkdown(text)}</div>`;
  chatMessages.appendChild(div);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendAssistantPlaceholder() {
  const div = document.createElement('div');
  div.className = 'message assistant-msg';
  div.innerHTML = `
    <div class="msg-header">⚡ PulseOps Agent</div>
    <div class="msg-body"><em>Reasoning across internal knowledge...</em></div>
  `;
  chatMessages.appendChild(div);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return div;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatMarkdown(text) {
  if (!text) return '';
  let safe = escapeHtml(text);

  // Extract fenced code blocks first
  const codeBlocks = [];
  safe = safe.replace(/```[\w-]*\r?\n([\s\S]*?)```/g, (_, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push(`<pre><code>${code.trim()}</code></pre>`);
    return `@@CODEBLOCK_${idx}@@`;
  });

  // Inline formatting
  safe = safe
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`([^`]+)`/g, '<code style="background:#0b1120;padding:2px 5px;border-radius:4px;color:#38bdf8;">$1</code>')
    .replace(/^### (.*)$/gm, '<strong style="font-size:14.5px;color:#e2e8f0;display:block;margin-top:8px;">$1</strong>')
    .replace(/^## (.*)$/gm, '<strong style="font-size:15px;color:#fff;display:block;margin-top:10px;">$1</strong>')
    .replace(/^- (.*)$/gm, '<li>$1</li>')
    .replace(/(<li>.*<\/li>(\r?\n)?)+/g, m => `<ul>${m.replace(/\r?\n/g, '')}</ul>`)
    .replace(/\r?\n\r?\n/g, '<br><br>')
    .replace(/\r?\n/g, '<br>');

  // Restore code blocks
  codeBlocks.forEach((html, idx) => {
    safe = safe.replace(`@@CODEBLOCK_${idx}@@`, html);
  });

  return safe;
}

function renderTransportBadge(transport) {
  if (transport === 'mcp') {
    return '<span class="transport-pill transport-mcp">MCP stdio</span>';
  }
  if (transport === 'local_hitl') {
    return '<span class="transport-pill transport-hitl">HITL local</span>';
  }
  return '<span class="transport-pill transport-local">in-process</span>';
}

function addLiveTraceCard(step, toolName, args, transport) {
  if (tracesContainer.querySelector('.empty-state')) {
    tracesContainer.innerHTML = '';
  }
  const item = document.createElement('div');
  item.className = 'trace-item';
  item.dataset.traceKey = `${step}-${toolName}`;
  item.innerHTML = `
    <div class="trace-item-header">
      <span class="trace-tool">🔧 #${escapeHtml(step || '?')} · ${escapeHtml(toolName)} ${renderTransportBadge(transport)}</span>
      <span class="trace-ms">running...</span>
    </div>
    <div style="font-size:11px;color:#94a3b8;">Arguments:</div>
    <pre class="trace-json">${escapeHtml(JSON.stringify(args, null, 2))}</pre>
  `;
  tracesContainer.prepend(item);
}

function updateLiveTraceCard(step, toolName, ok, latency) {
  const item = tracesContainer.querySelector(`[data-trace-key="${step}-${toolName}"]`);
  if (item) {
    const msSpan = item.querySelector('.trace-ms');
    if (msSpan) msSpan.textContent = `${latency}ms (${ok ? 'OK' : 'FAIL'})`;
  }
}

function addMemoryTraceCard(kind, lessons) {
  if (!lessons || lessons.length === 0) return;
  if (tracesContainer.querySelector('.empty-state')) {
    tracesContainer.innerHTML = '';
  }
  const item = document.createElement('div');
  const isLearned = kind === 'learned';
  item.className = `trace-item ${isLearned ? 'trace-learned-card' : 'trace-memory-card'}`;
  item.innerHTML = `
    <div class="trace-item-header">
      <span class="trace-tool">${isLearned ? '✨ Self-Learned Lesson' : '🧠 Memory Recall'}</span>
      <span class="trace-ms">${lessons.length} rule${lessons.length > 1 ? 's' : ''}</span>
    </div>
    <pre class="trace-json">${escapeHtml(lessons.map(l => `[${l.id}] ${l.rule}`).join('\n'))}</pre>
  `;
  tracesContainer.prepend(item);
}

async function refreshTraces(turnResult = null) {
  try {
    const res = await fetch(`/api/traces/${conversationId}`);
    if (!res.ok) return;
    const data = await res.json();
    traceCountPill.textContent = `${data.count} steps`;
    if (mobileTraceCount) mobileTraceCount.textContent = String(data.count);
    if (collapsedTraceCount) collapsedTraceCount.textContent = String(data.count);

    let html = '';
    if (turnResult && (turnResult.captured_lessons || []).length > 0) {
      html += `
        <div class="trace-item trace-learned-card">
          <div class="trace-item-header">
            <span class="trace-tool">✨ Self-Learned Lesson Captured</span>
            <span class="trace-ms">${turnResult.captured_lessons.length} new</span>
          </div>
          <pre class="trace-json">${escapeHtml(turnResult.captured_lessons.map(l => `[${l.id}] (${l.status}) ${l.rule}`).join('\n'))}</pre>
        </div>
      `;
    }
    if (turnResult && (turnResult.recalled_lessons || []).length > 0) {
      html += `
        <div class="trace-item trace-memory-card">
          <div class="trace-item-header">
            <span class="trace-tool">🧠 Episodic Memory Recall</span>
            <span class="trace-ms">${turnResult.recalled_lessons.length} active</span>
          </div>
          <pre class="trace-json">${escapeHtml(turnResult.recalled_lessons.map(l => `[${l.id}] ${l.rule}`).join('\n'))}</pre>
        </div>
      `;
    }

    if (data.traces.length > 0) {
      html += data.traces.map(t => `
        <div class="trace-item">
          <div class="trace-item-header">
            <span class="trace-tool">#${t.step_number} · ${escapeHtml(t.tool_name)} ${renderTransportBadge(t.transport)}</span>
            <span class="trace-ms">${t.latency_ms}ms</span>
          </div>
          <div style="font-size:11px;color:#94a3b8;">Input:</div>
          <pre class="trace-json">${escapeHtml(JSON.stringify(t.args_json, null, 2))}</pre>
          <div style="font-size:11px;color:#94a3b8;margin-top:4px;">Result:</div>
          <pre class="trace-json">${escapeHtml(JSON.stringify(t.result_json, null, 2))}</pre>
        </div>
      `).join('');
    }

    if (html) {
      tracesContainer.innerHTML = html;
    }
  } catch (e) {
    console.error(e);
  }
}

async function loadServices() {
  try {
    const res = await fetch('/api/services');
    if (!res.ok) return;
    const data = await res.json();
    catalogContainer.innerHTML = data.services.map(s => `
      <div class="svc-card">
        <div class="svc-header">
          <span class="svc-name">${escapeHtml(s.name)}</span>
          <span class="svc-slo">SLO: ${escapeHtml(s.slo_availability)}%</span>
        </div>
        <p style="font-size:12px;color:#cbd5e1;">${escapeHtml(s.description)}</p>
        <div class="svc-meta">
          <div>Team: <strong style="color:#fff">${escapeHtml(s.team)}</strong></div>
          <div>On-Call: <code style="color:#38bdf8">${escapeHtml(s.oncall)}</code></div>
          <div>Repo: <span style="font-family:var(--font-mono)">${escapeHtml(s.repo)}</span></div>
        </div>
        <div class="svc-deps">
          ${(s.depends_on || []).map(d => `<span class="dep-tag">${escapeHtml(d)}</span>`).join('')}
        </div>
      </div>
    `).join('');
  } catch (e) {
    catalogContainer.innerHTML = '<div class="empty-state">Failed to load services catalog.</div>';
  }
}

async function loadTickets() {
  try {
    const res = await fetch('/api/tickets/all');
    if (!res.ok) return;
    const data = await res.json();
    ticketBadge.textContent = data.count;

    ticketsContainer.innerHTML = data.tickets.map(t => `
      <div class="ticket-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <strong style="color:var(--accent-amber)">${escapeHtml(t.id)}</strong>
          <span class="dep-tag" style="background:#3b82f6;color:#fff">${escapeHtml(t.severity || 'P3')}</span>
        </div>
        <div style="font-weight:600;font-size:13px;margin-bottom:6px;">${escapeHtml(t.title)}</div>
        <div style="font-size:11px;color:#94a3b8;">
          Team: <strong>${escapeHtml(t.team)}</strong> · Status: <em>${escapeHtml(t.status)}</em> · ${t.is_draft ? '<span style="color:var(--accent-amber)">[Local Draft]</span>' : '<span style="color:var(--accent-green)">[Incident Record]</span>'}
        </div>
      </div>
    `).join('');
  } catch (e) {
    ticketsContainer.innerHTML = '<div class="empty-state">Failed to load tickets.</div>';
  }
}

async function loadPRs() {
  try {
    const [prsRes, sumsRes] = await Promise.all([
      fetch('/api/prs'),
      fetch('/api/prs/summaries')
    ]);
    const prData = await prsRes.json();
    const sumData = await sumsRes.json();

    const summariesMap = {};
    (sumData.summaries || []).forEach(s => summariesMap[s.pr_number] = s);

    prsContainer.innerHTML = prData.prs.map(p => {
      const sumRecord = summariesMap[p.number];
      return `
        <div class="pr-card">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
            <strong style="color:var(--accent-purple)">PR #${escapeHtml(p.number)}</strong>
            <span class="dep-tag" style="background:#1e293b;color:var(--accent-green)">Risk: ${escapeHtml(sumRecord ? sumRecord.risk_level : p.risk_level)}</span>
          </div>
          <div style="font-size:13px;font-weight:600;margin-bottom:6px;">${escapeHtml(p.title)}</div>
          <p style="font-size:12px;color:#cbd5e1;margin-bottom:8px;">${escapeHtml(p.description)}</p>
          <div style="font-size:11px;color:#94a3b8;">
            Author: <code>@${escapeHtml(p.author)}</code> · Files: ${p.files_changed ? p.files_changed.length : 'N/A'}
          </div>
          ${sumRecord ? `
            <div style="margin-top:8px;padding-top:8px;border-top:1px solid #334155;font-size:11px;color:#7dd3fc;">
              <strong>Persisted Notes:</strong> ${escapeHtml(sumRecord.risk_notes)}
            </div>
          ` : ''}
        </div>
      `;
    }).join('');
  } catch (e) {
    prsContainer.innerHTML = '<div class="empty-state">Failed to load pull requests.</div>';
  }
}

// Lesson Filter Buttons
lessonFilterBtns.forEach(btn => {
  btn.addEventListener('click', () => {
    lessonFilterBtns.forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    activeLessonFilter = btn.dataset.status || '';
    loadLessons();
  });
});

async function loadLessons() {
  if (!lessonsContainer) return;
  try {
    const url = activeLessonFilter ? `/api/lessons?status=${encodeURIComponent(activeLessonFilter)}` : '/api/lessons';
    const res = await fetch(url);
    if (!res.ok) return;
    const data = await res.json();
    if (lessonsBadge) lessonsBadge.textContent = data.active_count ?? data.count;

    if (!data.lessons || data.lessons.length === 0) {
      lessonsContainer.innerHTML = '<div class="empty-state">No learned lessons match this filter yet.</div>';
      return;
    }

    lessonsContainer.innerHTML = data.lessons.map(l => {
      const statusCls = l.status === 'ACTIVE'
        ? 'status-pill-active'
        : (l.status === 'CANDIDATE' ? 'status-pill-candidate' : 'status-pill-disabled');
      return `
        <div class="lesson-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong style="color:var(--accent-cyan)">${escapeHtml(l.id)}</strong>
            <span class="dep-tag ${statusCls}">${escapeHtml(l.status)}</span>
          </div>
          <div style="font-size:12px;color:#94a3b8;">
            Trigger: <code style="color:#e2e8f0">${escapeHtml(l.trigger_pattern)}</code> · Source: <strong>${escapeHtml(l.source_type)}</strong>
          </div>
          <div style="font-size:12px;color:#fca5a5;">
            <strong>Original Mistake:</strong> ${escapeHtml(l.mistake_summary)}
          </div>
          <div style="font-size:12.5px;color:#f8fafc;background:#0b1120;padding:8px 10px;border-radius:6px;border:1px solid #334155;">
            <strong>Learned Rule:</strong> ${escapeHtml(l.correction_rule)}
          </div>
          <div style="font-size:11px;color:#94a3b8;">
            Hits: <strong>${l.hit_count}</strong> · Helpful: <strong>${l.helpful_count}</strong> · Confidence: <strong>${Math.round((l.confidence || 0.85) * 100)}%</strong>
          </div>
          <div class="lesson-actions">
            ${l.status !== 'ACTIVE' ? `<button class="fb-btn" onclick="updateLessonStatus('${escapeHtml(l.id)}', 'ACTIVE')">✔ Approve</button>` : ''}
            ${l.status !== 'DISABLED' ? `<button class="fb-btn" onclick="updateLessonStatus('${escapeHtml(l.id)}', 'DISABLED')">⏸ Disable</button>` : ''}
            <button class="fb-btn" onclick="deleteLesson('${escapeHtml(l.id)}')">🗑 Delete</button>
          </div>
        </div>
      `;
    }).join('');
  } catch (e) {
    lessonsContainer.innerHTML = '<div class="empty-state">Failed to load learned lessons.</div>';
  }
}

window.updateLessonStatus = async function(lessonId, status) {
  await fetch(`/api/lessons/${encodeURIComponent(lessonId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status })
  });
  await loadLessons();
  refreshHeaderCounts();
};

window.deleteLesson = async function(lessonId) {
  await fetch(`/api/lessons/${encodeURIComponent(lessonId)}`, { method: 'DELETE' });
  await loadLessons();
  refreshHeaderCounts();
};

function refreshHeaderCounts() {
  fetch('/api/tickets/all').then(r => r.json()).then(d => ticketBadge.textContent = d.count).catch(() => {});
  fetch('/api/prs').then(r => r.json()).then(d => prBadge.textContent = d.count).catch(() => {});
  fetch('/api/lessons').then(r => r.json()).then(d => {
    if (lessonsBadge) lessonsBadge.textContent = d.active_count ?? d.count;
  }).catch(() => {});
}

// Initial counts fetch
refreshHeaderCounts();
