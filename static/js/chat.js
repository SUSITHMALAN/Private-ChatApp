(function () {
  const me = window.CURRENT_USER;
  const socket = io();

  const contactListEl = document.getElementById('contactList');
  const contactSearch = document.getElementById('contactSearch');
  const chatEmpty = document.getElementById('chatEmpty');
  const chatActive = document.getElementById('chatActive');
  const chatAvatar = document.getElementById('chatAvatar');
  const chatContactName = document.getElementById('chatContactName');
  const chatContactStatus = document.getElementById('chatContactStatus');
  const messagesEl = document.getElementById('messages');
  const composerForm = document.getElementById('composerForm');
  const messageInput = document.getElementById('messageInput');

  let contacts = [];
  let activeContact = null;
  let typingTimeout = null;

  function timeLabel(iso) {
    const d = new Date(iso);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  function dayLabel(iso) {
    const d = new Date(iso);
    const today = new Date();
    if (d.toDateString() === today.toDateString()) return 'Today';
    const yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    if (d.toDateString() === yesterday.toDateString()) return 'Yesterday';
    return d.toLocaleDateString();
  }

  function renderContacts() {
    const filter = contactSearch.value.trim().toLowerCase();
    contactListEl.innerHTML = '';
    contacts
      .filter(c => c.username.toLowerCase().includes(filter))
      .forEach(c => {
        const row = document.createElement('div');
        row.className = 'contact' + (activeContact && activeContact.id === c.id ? ' active' : '');
        row.onclick = () => openChat(c);

        row.innerHTML = `
          <div class="contact-avatar-wrap">
            <div class="avatar" style="background:${c.color}">${c.initial}</div>
            <span class="online-dot ${c.online ? 'show' : ''}"></span>
          </div>
          <div class="contact-info">
            <div class="contact-top">
              <span class="contact-name">${c.username}</span>
              <span class="contact-time">${c.last_time ? timeLabel(c.last_time) : ''}</span>
            </div>
            <div class="contact-top">
              <span class="contact-preview">${c.last_message ? escapeHtml(c.last_message) : 'Say hello 👋'}</span>
              ${c.unread ? `<span class="unread-badge">${c.unread}</span>` : ''}
            </div>
          </div>
        `;
        contactListEl.appendChild(row);
      });
  }

  function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  async function loadContacts() {
    const res = await fetch('/api/contacts');
    contacts = await res.json();
    renderContacts();
    if (activeContact) {
      const updated = contacts.find(c => c.id === activeContact.id);
      if (updated) {
        activeContact = updated;
        updateChatHeader();
      }
    }
  }

  function updateChatHeader() {
    chatAvatar.style.background = activeContact.color;
    chatAvatar.textContent = activeContact.initial;
    chatContactName.textContent = activeContact.username;
    chatContactStatus.textContent = activeContact.online ? 'online' : 'offline';
  }

  async function openChat(contact) {
    activeContact = contact;
    chatEmpty.style.display = 'none';
    chatActive.style.display = 'flex';
    updateChatHeader();
    renderContacts();

    const res = await fetch(`/api/messages/${contact.id}`);
    const msgs = await res.json();
    renderMessages(msgs);
    loadContacts(); // refresh unread counts
  }

  function renderMessages(msgs) {
    messagesEl.innerHTML = '';
    let lastDay = null;
    msgs.forEach(m => {
      const day = dayLabel(m.timestamp);
      if (day !== lastDay) {
        const sep = document.createElement('div');
        sep.className = 'date-sep';
        sep.textContent = day;
        messagesEl.appendChild(sep);
        lastDay = day;
      }
      appendBubble(m);
    });
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function appendBubble(m) {
    const out = m.sender_id === me.id;
    const row = document.createElement('div');
    row.className = 'bubble-row ' + (out ? 'out' : 'in');
    row.innerHTML = `
      <div class="bubble ${out ? 'out' : 'in'}">
        ${escapeHtml(m.content)}
        <div class="bubble-time">${timeLabel(m.timestamp)}</div>
      </div>
    `;
    messagesEl.appendChild(row);
  }

  contactSearch.addEventListener('input', renderContacts);

  composerForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const content = messageInput.value.trim();
    if (!content || !activeContact) return;
    socket.emit('send_message', { receiver_id: activeContact.id, content });
    messageInput.value = '';
    socket.emit('typing', { receiver_id: activeContact.id, is_typing: false });
  });

  messageInput.addEventListener('input', () => {
    if (!activeContact) return;
    socket.emit('typing', { receiver_id: activeContact.id, is_typing: true });
    clearTimeout(typingTimeout);
    typingTimeout = setTimeout(() => {
      socket.emit('typing', { receiver_id: activeContact.id, is_typing: false });
    }, 1500);
  });

  socket.on('new_message', (m) => {
    if (activeContact && (m.sender_id === activeContact.id || m.receiver_id === activeContact.id)) {
      appendBubble(m);
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }
    loadContacts();
  });

  socket.on('presence', (data) => {
    const c = contacts.find(c => c.id === data.user_id);
    if (c) c.online = data.online;
    renderContacts();
    if (activeContact && activeContact.id === data.user_id) {
      activeContact.online = data.online;
      updateChatHeader();
    }
  });

  socket.on('typing', (data) => {
    if (activeContact && data.user_id === activeContact.id) {
      chatContactStatus.textContent = data.is_typing ? 'typing...' : (activeContact.online ? 'online' : 'offline');
    }
  });

  loadContacts();
  setInterval(loadContacts, 8000);
})();
