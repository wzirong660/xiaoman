(() => {
  const $ = (s) => document.querySelector(s);
  const feed = $('#feed'), text = $('#text'), form = $('#form'), send = $('#send');
  const typing = $('#typing'), empty = $('#empty'), fileInput = $('#file');
  const preview = $('#preview'), previewImg = $('#previewImg');
  let session = localStorage.getItem('xm_session') || ('web_' + Math.random().toString(36).slice(2, 10));
  localStorage.setItem('xm_session', session);
  let imageData = null, busy = false;

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const now = () => new Date().toLocaleTimeString('zh-CN', {hour:'2-digit', minute:'2-digit'});
  const rid = () => 'web-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7);

  async function api(path, opts = {}) {
    const res = await fetch(path, {headers:{'Content-Type':'application/json', ...(opts.headers||{})}, ...opts});
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || ('请求失败 ' + res.status));
    return data;
  }

  function scroll() { feed.scrollTop = feed.scrollHeight; }
  function hideEmpty() { if (empty) empty.style.display = 'none'; }

  function add(role, content, image) {
    hideEmpty();
    const wrap = document.createElement('div');
    wrap.className = 'msg ' + (role === 'me' ? 'user' : role);
    wrap.innerHTML = (role === 'her' ? '<div class="avatar">满</div>' : '') +
      '<div><div class="bubble">' + (image ? '<img src="' + image + '" alt="">' : '') + esc(content) + '</div>' +
      '<div class="meta">' + now() + '</div></div>';
    feed.appendChild(wrap); scroll();
  }

  function addMany(role, content) {
    const parts = String(content || '').split(/\n+/).map(x => x.trim()).filter(Boolean);
    if (!parts.length) return;
    parts.forEach((p, i) => setTimeout(() => add(role, p), i * 260));
  }

  async function refreshState() {
    try {
      const d = await api('/api/state?session_id=' + encodeURIComponent(session));
      const s = d.state || {};
      $('#stage').textContent = 'stage ' + (s.relationship_stage ?? '?');
      $('#stageHint').textContent = stageHint(Number(s.relationship_stage || 0));
      $('#mood').textContent = s.mood || '—';
      $('#activity').textContent = s.activity || '—';
      $('#topStatus').textContent = (s.presence || '在线 · 不同城');
      $('#conn').textContent = '在线 · 测试版';
      $('#msgCount').textContent = (s.message_count || 0) + ' 条';
    } catch (e) {
      $('#conn').textContent = '连接断开';
      $('#topStatus').textContent = '离线';
    }
  }
  function stageHint(n) {
    return ({0:'刚认识，有分寸',1:'朋友，聊得来',2:'亲近，会惦记',3:'暧昧期，会试探'})[n] || '刚认识';
  }

  async function loadHistory() {
    try {
      const d = await api('/api/history?session_id=' + encodeURIComponent(session) + '&limit=50');
      if (!d.messages || !d.messages.length) return;
      if (empty) empty.style.display = 'none';
      d.messages.forEach(m => add(m.role === 'user' ? 'me' : 'her', m.content));
    } catch (e) {}
  }

  async function pending() {
    try {
      const d = await api('/api/pending?session_id=' + encodeURIComponent(session));
      for (const t of (d.tasks || [])) {
        try {
          const a = await api('/api/task/ack', {method:'POST', body:JSON.stringify({id:t.id, session_id:session, ok:true})});
          if (a.ok) addMany('her', t.text);
        } catch (e) {
          await api('/api/task/ack', {method:'POST', body:JSON.stringify({id:t.id, session_id:session, ok:false, error:String(e.message||'ui')})}).catch(()=>{});
        }
      }
    } catch (e) {}
  }

  async function sendMessage() {
    const msg = text.value.trim();
    if ((!msg && !imageData) || busy) return;
    busy = true; send.disabled = true;
    const pic = imageData;
    add('me', msg || '看看这个', pic);
    text.value = ''; text.style.height = 'auto';
    imageData = null; preview.hidden = true; previewImg.src = '';
    typing.hidden = false; scroll();
    try {
      const body = {message: msg || '看看这个', session_id: session, request_id: rid()};
      if (pic) body.image = pic;
      const d = await api('/api/chat', {method:'POST', body:JSON.stringify(body)});
      typing.hidden = true;
      addMany('her', d.reply);
      refreshState();
    } catch (e) {
      typing.hidden = true;
      addMany('her', '（连接断了：' + e.message + '）');
    } finally {
      busy = false; send.disabled = false; text.focus();
    }
  }

  form.addEventListener('submit', (e) => { e.preventDefault(); sendMessage(); });
  text.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });
  text.addEventListener('input', () => {
    text.style.height = 'auto'; text.style.height = Math.min(120, text.scrollHeight) + 'px';
  });

  fileInput.addEventListener('change', () => {
    const f = fileInput.files && fileInput.files[0];
    if (!f) return;
    if (!f.type.startsWith('image/')) return alert('只支持图片');
    if (f.size > 5 * 1024 * 1024) return alert('图片最大 5MB');
    const r = new FileReader();
    r.onload = () => { imageData = r.result; previewImg.src = imageData; preview.hidden = false; };
    r.readAsDataURL(f);
    fileInput.value = '';
  });
  $('#removeImg').addEventListener('click', () => { imageData = null; preview.hidden = true; previewImg.src = ''; });
  $('#newChat').addEventListener('click', () => {
    if (!confirm('开一个新会话？当前页面记录会清空。')) return;
    session = 'web_' + Math.random().toString(36).slice(2, 10);
    localStorage.setItem('xm_session', session);
    feed.querySelectorAll('.msg').forEach(x => x.remove());
    if (empty) empty.style.display = '';
    refreshState();
  });
  $('#refresh').addEventListener('click', () => { loadHistory(); refreshState(); pending(); });

  loadHistory(); refreshState(); pending();
  setInterval(refreshState, 10000);
  setInterval(pending, 30000);
})();
