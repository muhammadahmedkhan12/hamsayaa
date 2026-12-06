// ============================================================================
// Hamsayaa Interactive Website & Live Admin Dashboard Engine
// ============================================================================

document.addEventListener('DOMContentLoaded', () => {
  lucide.createIcons();
  renderOverview();
  renderInvoices();
  renderComplaints();
  renderPolls();
  updatePricing();
});

// ----------------------------------------------------------------------------
// 1. STATE & DATA (Synced between WhatsApp Simulator & Admin Dashboard)
// ----------------------------------------------------------------------------
let state = {
  currentFilter: 'All',
  ticketCounter: 1042,
  passesToday: 14,
  invoices: [
    {
      id: 'inv-101',
      unit: 'Block A • 101',
      resident: 'Muhammad Ahmed',
      phone: '+92 300 1234567',
      baseFee: 6500,
      arrears: 5000,
      status: 'Pending Review',
      txId: 'MEZN-98412055',
      bank: 'Meezan Bank (Raast)',
      submittedAmount: 11500
    },
    {
      id: 'inv-204',
      unit: 'Block B • 204',
      resident: 'Sarah Khan',
      phone: '+92 321 9876543',
      baseFee: 6500,
      arrears: 0,
      status: 'Pending Review',
      txId: 'HBL-44291083',
      bank: 'HBL Mobile',
      submittedAmount: 6500
    },
    {
      id: 'inv-302',
      unit: 'Block C • 302',
      resident: 'Bilal Sheikh',
      phone: '+92 333 3456789',
      baseFee: 6500,
      arrears: 13000,
      status: 'Overdue',
      txId: null,
      bank: null,
      submittedAmount: 0
    },
    {
      id: 'inv-105',
      unit: 'Block A • 105',
      resident: 'Usman Tariq',
      phone: '+92 345 1122334',
      baseFee: 6500,
      arrears: 0,
      status: 'Verified',
      txId: 'JC-77120934',
      bank: 'JazzCash',
      submittedAmount: 6500
    }
  ],
  complaints: [
    {
      id: 'TCK-1041',
      unit: '202',
      building: 'Block B',
      resident: 'Ayesha Siddiqui',
      category: 'Electrical & Power',
      description: 'Corridor emergency light flickering near elevator lobby.',
      status: 'open'
    },
    {
      id: 'TCK-1040',
      unit: '404',
      building: 'Block A',
      resident: 'Zainab Raza',
      category: 'Water & Plumbing',
      description: 'Motor pump pressure is very low on 4th floor since morning.',
      status: 'needs_human_review'
    },
    {
      id: 'TCK-1039',
      unit: '103',
      building: 'Block C',
      resident: 'Kamran Ali',
      category: 'Elevators & Lifts',
      description: 'Service lift door sensor taking 10+ seconds to close.',
      status: 'open'
    }
  ],
  vehicleLogs: [
    {
      plate: 'KHI-8842',
      visitor: 'Guest of Unit B-204',
      entryTime: 'Today, 09:15 AM (Pass Expired)',
      isRegistered: false,
      isOverstay: true
    },
    {
      plate: 'LEE-1234',
      visitor: 'Muhammad Ahmed (Unit A-101)',
      entryTime: 'Today, 11:40 AM',
      isRegistered: true,
      isOverstay: false
    },
    {
      plate: 'ABC-907',
      visitor: 'Tariq Mehmood (Guest Pass LV-4821)',
      entryTime: 'Today, 12:05 PM',
      isRegistered: false,
      isOverstay: false
    }
  ],
  polls: [
    {
      id: 'poll-1',
      title: 'Solar Backup Upgrade for Common Elevators',
      deadline: 'Closes in 2 days',
      totalVotes: 68,
      options: [
        { label: 'Approve Rs. 1,500 one-time levy', votes: 49 },
        { label: 'Defer to next quarter', votes: 14 },
        { label: 'Need vendor quotes first', votes: 5 }
      ]
    },
    {
      id: 'poll-2',
      title: 'Weekend Fumigation & Pest Control Timing',
      deadline: 'Closes in 5 days',
      totalVotes: 54,
      options: [
        { label: 'Saturday Morning (9 AM - 12 PM)', votes: 36 },
        { label: 'Sunday Evening (4 PM - 7 PM)', votes: 18 }
      ]
    }
  ]
};

// ----------------------------------------------------------------------------
// 2. WHATSAPP SIMULATOR
// ----------------------------------------------------------------------------
const chatBody = document.getElementById('wa-chat-body');
let isTyping = false;

function getCurrentTime() {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function appendUserMessage(text, isVoice = false, isImage = false) {
  const wrapper = document.createElement('div');
  wrapper.className = 'flex justify-end animate-bubble';

  let mediaBadge = '';
  if (isVoice) {
    mediaBadge = `
      <div class="flex items-center gap-2 bg-brand-500/15 px-2.5 py-1.5 rounded-lg mb-1.5 text-navy">
        <i data-lucide="mic" class="w-4 h-4 text-brand-600"></i>
        <div class="flex-1 h-1.5 bg-brand-500/25 rounded-full overflow-hidden">
          <div class="w-2/3 h-full bg-brand-500 rounded-full"></div>
        </div>
        <span class="text-[10px] font-mono">0:06</span>
      </div>`;
  } else if (isImage) {
    mediaBadge = `
      <div class="flex items-center gap-2 bg-brand-500/10 px-2.5 py-1.5 rounded-lg mb-1.5 text-navy border border-brand-500/20">
        <i data-lucide="image" class="w-4 h-4 text-brand-600"></i>
        <span class="text-xs font-medium">meezan_transfer_slip.jpg</span>
      </div>`;
  }

  wrapper.innerHTML = `
    <div class="max-w-[85%] bg-[#d9fdd3] text-slate-800 rounded-xl rounded-tr-none px-3.5 py-2 shadow-sm border border-emerald-200/70">
      ${mediaBadge}
      <p>${escapeHtml(text)}</p>
      <div class="text-[10px] text-slate-500 text-right mt-1 flex items-center justify-end gap-1">
        <span>${getCurrentTime()}</span>
        <span class="text-[#53bdeb] font-bold">✓✓</span>
      </div>
    </div>
  `;
  chatBody.appendChild(wrapper);
  lucide.createIcons();
  chatBody.scrollTop = chatBody.scrollHeight;
}

function showTypingIndicator() {
  const el = document.createElement('div');
  el.id = 'wa-typing';
  el.className = 'flex justify-start animate-bubble';
  el.innerHTML = `
    <div class="bg-white rounded-2xl rounded-tl-sm px-4 py-3 shadow-sm border border-slate-100 flex items-center gap-1.5">
      <span class="w-2 h-2 rounded-full bg-slate-400 typing-dot"></span>
      <span class="w-2 h-2 rounded-full bg-slate-400 typing-dot"></span>
      <span class="w-2 h-2 rounded-full bg-slate-400 typing-dot"></span>
    </div>
  `;
  chatBody.appendChild(el);
  chatBody.scrollTop = chatBody.scrollHeight;
}

function removeTypingIndicator() {
  const el = document.getElementById('wa-typing');
  if (el) el.remove();
}

function appendBotMessage(htmlContent) {
  const wrapper = document.createElement('div');
  wrapper.className = 'flex justify-start animate-bubble';
  wrapper.innerHTML = `
    <div class="max-w-[88%] bg-white rounded-2xl rounded-tl-sm px-3.5 py-2.5 shadow-sm border border-slate-100 text-slate-700">
      ${htmlContent}
      <div class="text-[10px] text-slate-400 text-right mt-1">${getCurrentTime()}</div>
    </div>
  `;
  chatBody.appendChild(wrapper);
  lucide.createIcons();
  chatBody.scrollTop = chatBody.scrollHeight;
}

function triggerScenario(type) {
  if (isTyping) return;

  if (type === 'complaint') {
    appendUserMessage('Kitchen tap is leaking badly in my apartment');
    respondWithDelay(() => {
      state.ticketCounter++;
      const ticketId = `TCK-${state.ticketCounter}`;
      state.complaints.unshift({
        id: ticketId,
        unit: '101',
        building: 'Block A',
        resident: 'Muhammad Ahmed',
        category: 'Water & Plumbing',
        description: 'Kitchen tap leaking badly in Unit A-101.',
        status: 'open'
      });
      renderOverview();
      renderComplaints();
      updateSyncBanner(`New ticket ${ticketId} added to Admin Dashboard!`);

      appendBotMessage(`
        <p>Sorry to hear that, Ahmed. I've logged this for <strong>Unit A-101</strong>:</p>
        <div class="mt-2 p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1">
          <div><strong>• Ticket ID:</strong> <span class="font-mono text-brand-600">${ticketId}</span></div>
          <div><strong>• Category:</strong> Water &amp; Plumbing</div>
          <div><strong>• Status:</strong> Open (Plumber notified)</div>
        </div>
        <p class="mt-2 text-xs text-slate-500">Our maintenance team will respond shortly.</p>
      `);
    });
  } else if (type === 'dues') {
    appendUserMessage('Mera is mahinay ka bill kitna hai?');
    respondWithDelay(() => {
      appendBotMessage(`
        <p>Assalam-o-Alaikum Ahmed! Aapka <strong>Unit A-101</strong> ka current maintenance breakdown yeh hai:</p>
        <div class="mt-2 p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1 font-mono">
          <div>• Current Month Fee: Rs. 6,500</div>
          <div>• Unpaid Arrears: &nbsp;&nbsp;&nbsp;Rs. 5,000</div>
          <div class="pt-1 border-t border-slate-200 font-bold text-navy">• Total Payable: &nbsp;&nbsp;&nbsp;&nbsp;Rs. 11,500</div>
        </div>
        <p class="mt-2 text-xs"><strong>Bank Account:</strong> Meezan Bank • A/C 01020304050607 (Lakeview Maint). Transfer ke baad slip ki photo yahan bhej dein.</p>
      `);
    });
  } else if (type === 'receipt') {
    appendUserMessage('Sent payment receipt for Rs. 11,500', false, true);
    respondWithDelay(() => {
      updateSyncBanner('Payment slip received — ready for Admin verification in Finance!');
      appendBotMessage(`
        <p class="font-semibold text-brand-600">✅ Payment Slip Received</p>
        <div class="mt-2 p-2.5 rounded-lg bg-brand-50 border border-brand-100 text-xs space-y-1">
          <div><strong>• Reference:</strong> <span class="font-mono">MEZN-98412055</span></div>
          <div><strong>• Amount:</strong> Rs. 11,500</div>
          <div><strong>• Account:</strong> Lakeview Maintenance Account</div>
        </div>
        <p class="mt-2 text-xs text-slate-600">Submitted to your society office for confirmation. You'll receive an official receipt once approved.</p>
      `);
    }, 1100);
  } else if (type === 'pass') {
    appendUserMessage('Create visitor pass for Ali Khan, car ABC-123 today 4 PM - 9 PM');
    respondWithDelay(() => {
      state.passesToday++;
      const passCode = `LV-${Math.floor(1000 + Math.random() * 8999)}`;
      state.vehicleLogs.unshift({
        plate: 'ABC-123',
        visitor: `Ali Khan (Guest Pass ${passCode})`,
        entryTime: 'Valid Today, 4:00 PM - 9:00 PM',
        isRegistered: false,
        isOverstay: false
      });
      renderOverview();
      updateSyncBanner(`Guest pass ${passCode} synced to Live Gate Logs!`);

      appendBotMessage(`
        <p>Digital Gate Pass generated for <strong>Unit A-101</strong>:</p>
        <div class="mt-2 p-3 rounded-lg bg-brand-500 text-white text-xs space-y-1">
          <div class="flex justify-between items-center border-b border-white/20 pb-1.5 mb-1.5">
            <span class="font-bold">LAKEVIEW GATE PASS</span>
            <span class="font-mono bg-white/20 px-1.5 py-0.5 rounded">${passCode}</span>
          </div>
          <div><strong>Guest:</strong> Ali Khan</div>
          <div><strong>Vehicle:</strong> ABC-123</div>
          <div><strong>Valid:</strong> Today, 4:00 PM – 9:00 PM</div>
        </div>
        <p class="mt-2 text-xs text-slate-500">Please forward this pass to your guest to show at the gate.</p>
      `);
    });
  } else if (type === 'voice') {
    appendUserMessage('Main block A se bol raha hoon, hamari lift ka button kaam nahi kar raha.', true, false);
    respondWithDelay(() => {
      state.ticketCounter++;
      const ticketId = `TCK-${state.ticketCounter}`;
      state.complaints.unshift({
        id: ticketId,
        unit: '101',
        building: 'Block A',
        resident: 'Muhammad Ahmed',
        category: 'Elevators & Lifts',
        description: 'Block A lift button kaam nahi kar raha.',
        status: 'open'
      });
      renderOverview();
      renderComplaints();
      updateSyncBanner(`Voice note logged as ${ticketId} in Admin Dashboard!`);

      appendBotMessage(`
        <p>Shukriya Ahmed! Maine aapki complaint darj kar li hai:</p>
        <div class="mt-1.5 text-xs space-y-0.5">
          <div>• <strong>Ticket ID:</strong> <span class="font-mono text-brand-600">${ticketId}</span></div>
          <div>• <strong>Category:</strong> Elevators &amp; Lifts</div>
        </div>
        <p class="mt-1.5 text-xs text-slate-500">Maintenance team ko inform kar diya gaya hai.</p>
      `);
    }, 1100);
  }
}

function handleCustomChat(e) {
  e.preventDefault();
  const input = document.getElementById('wa-input');
  const text = input.value.trim();
  if (!text || isTyping) return;

  input.value = '';
  appendUserMessage(text);

  const lower = text.toLowerCase();
  respondWithDelay(() => {
    if (lower.includes('bill') || lower.includes('due') || lower.includes('kitna') || lower.includes('pay')) {
      appendBotMessage(`
        <p>Your current payable for <strong>Unit A-101</strong> is <strong>Rs. 11,500</strong> (Rs. 6,500 current + Rs. 5,000 arrears).</p>
        <p class="mt-1.5 text-xs text-slate-500">Send a photo of your transfer slip anytime to submit for verification!</p>
      `);
    } else if (lower.includes('water') || lower.includes('pani') || lower.includes('light') || lower.includes('leak') || lower.includes('lift')) {
      state.ticketCounter++;
      const ticketId = `TCK-${state.ticketCounter}`;
      state.complaints.unshift({
        id: ticketId,
        unit: '101',
        building: 'Block A',
        resident: 'Muhammad Ahmed',
        category: 'General Maintenance',
        description: text,
        status: 'open'
      });
      renderOverview();
      renderComplaints();
      updateSyncBanner(`Ticket ${ticketId} created & synced to Admin Dashboard!`);
      appendBotMessage(`
        <p>Got it — I've logged Ticket <strong class="font-mono text-brand-600">${ticketId}</strong> for <strong>Unit A-101</strong>. Our maintenance team has been notified.</p>
      `);
    } else if (lower.includes('pass') || lower.includes('guest') || lower.includes('visitor')) {
      appendBotMessage(`
        <p>I can issue a Guest Pass right away! Please share your guest's <strong>Full Name</strong>, <strong>CNIC</strong>, and <strong>Vehicle Plate</strong>.</p>
      `);
    } else {
      appendBotMessage(`
        <p>Thanks for messaging Lakeview Apartments! I can help you with <strong>maintenance complaints</strong>, <strong>monthly bills &amp; slips</strong>, <strong>visitor passes</strong>, or <strong>community polls</strong>.</p>
      `);
    }
  });
}

function respondWithDelay(callback, delay = 850) {
  isTyping = true;
  document.getElementById('wa-status-text').textContent = 'typing...';
  showTypingIndicator();

  setTimeout(() => {
    removeTypingIndicator();
    document.getElementById('wa-status-text').textContent = 'online • Unit A-101';
    callback();
    isTyping = false;
  }, delay);
}

function resetChat() {
  chatBody.innerHTML = `
    <div class="flex justify-start animate-bubble">
      <div class="max-w-[85%] bg-white rounded-2xl rounded-tl-sm px-3.5 py-2.5 shadow-sm border border-slate-100 text-slate-700">
        <p class="font-semibold text-navy text-xs mb-1">Assalam-o-Alaikum, Ahmed!</p>
        <p>Conversation reset. Tap any scenario below or type a message in English or Roman Urdu.</p>
        <div class="text-[10px] text-slate-400 text-right mt-1">${getCurrentTime()}</div>
      </div>
    </div>
  `;
}

function updateSyncBanner(msg) {
  const banner = document.getElementById('sync-banner-text');
  banner.textContent = msg;
  banner.classList.add('text-brand-600', 'font-semibold');
  setTimeout(() => {
    banner.classList.remove('text-brand-600', 'font-semibold');
  }, 3000);
}

// ----------------------------------------------------------------------------
// 3. EXACT REPO ADMIN DASHBOARD NAVIGATION & RENDERERS
// ----------------------------------------------------------------------------
function switchDashPage(pageName) {
  ['overview', 'tickets', 'finance', 'polls'].forEach((p) => {
    document.getElementById(`dash-page-${p}`).classList.toggle('hidden', p !== pageName);
    const navBtn = document.getElementById(`nav-${p}`);
    if (navBtn) navBtn.classList.toggle('active', p === pageName);
  });
}

function refreshDashboardDemo() {
  const icon = document.getElementById('refresh-icon');
  icon.classList.add('animate-spin');
  setTimeout(() => {
    icon.classList.remove('animate-spin');
    renderOverview();
    showToast('Dashboard synced with live society data');
  }, 600);
}

function renderOverview() {
  const openTickets = state.complaints.filter((c) => c.status !== 'resolved');
  document.getElementById('kpi-open-tickets').textContent = openTickets.length;
  document.getElementById('kpi-passes').textContent = state.passesToday;

  const overdueInvs = state.invoices.filter((i) => i.status === 'Overdue');
  const overdueTotal = overdueInvs.reduce((acc, i) => acc + i.baseFee + i.arrears, 0);
  document.getElementById('kpi-overdue-total').textContent = `Rs.${overdueTotal.toLocaleString()}`;
  document.getElementById('kpi-overdue-sub').textContent = overdueInvs.length > 0
    ? `${overdueInvs.length} overdue invoice pending`
    : 'All maintenance dues cleared';

  if (openTickets.length > 0) {
    document.getElementById('kpi-ticket-sub').textContent = `Latest: ${openTickets[0].category} · Unit ${openTickets[0].unit}`;
  } else {
    document.getElementById('kpi-ticket-sub').textContent = 'All resident tickets resolved';
  }

  // Render Split-View: Recent Complaints
  const compEl = document.getElementById('overview-complaints-list');
  compEl.innerHTML = state.complaints.slice(0, 4).map((c) => {
    let pill = `<span class="status-pill status-pill-unpaid">Open</span>`;
    if (c.status === 'needs_human_review') {
      pill = `<span class="status-pill bg-amber-100 text-amber-800 border border-amber-300 font-bold">Needs Review</span>`;
    } else if (c.status === 'resolved') {
      pill = `<span class="status-pill status-pill-paid">✓ Resolved</span>`;
    }

    return `
      <div class="p-4 hover:bg-slate-50/60 transition-colors space-y-1.5">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2 min-w-0">
            <span class="font-mono text-[11px] font-bold text-navy bg-slate-100 px-2 py-0.5 rounded border border-slate-200 shrink-0">${c.id}</span>
            <span class="text-xs font-bold text-slate-800 truncate">${c.building} - Unit ${c.unit} (${c.resident})</span>
          </div>
          ${pill}
        </div>
        <p class="text-xs text-slate-600 line-clamp-2">${escapeHtml(c.description)}</p>
        <p class="text-[10px] text-slate-400 font-mono">Category: ${c.category}</p>
      </div>
    `;
  }).join('');

  // Render Split-View: Live Gate & Vehicle Logs
  const vehEl = document.getElementById('overview-vehicles-list');
  vehEl.innerHTML = state.vehicleLogs.slice(0, 4).map((vl) => {
    let badge = `<span class="status-pill bg-blue-50 text-blue-700 border border-blue-200 font-bold">GUEST PASS</span>`;
    if (vl.isOverstay) {
      badge = `<span class="status-pill status-pill-overdue">OVERSTAY</span>`;
    } else if (vl.isRegistered) {
      badge = `<span class="status-pill status-pill-paid">RESIDENT</span>`;
    }

    return `
      <div class="p-4 hover:bg-slate-50/60 transition-colors flex items-center justify-between gap-3">
        <div class="space-y-1 min-w-0">
          <div class="flex items-center gap-2">
            <span class="font-mono text-xs font-bold text-slate-800 bg-slate-100 px-2 py-0.5 rounded border border-slate-200">${vl.plate}</span>
            <span class="text-xs font-semibold text-slate-700 truncate">${vl.visitor}</span>
          </div>
          <p class="text-[11px] text-slate-500 font-mono">Entry: ${vl.entryTime}</p>
        </div>
        ${badge}
      </div>
    `;
  }).join('');
}

function filterDashboardSearch() {
  const q = document.getElementById('dash-search').value.toLowerCase().trim();
  if (!q) {
    renderOverview();
    return;
  }
  showToast(`Searching records matching "${q}"...`);
}

function filterInvoices(filter) {
  state.currentFilter = filter;
  document.querySelectorAll('.inv-filter').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.filter === filter);
  });
  renderInvoices();
}

function renderInvoices() {
  const tbody = document.getElementById('invoices-table-body');
  const filtered = state.currentFilter === 'All'
    ? state.invoices
    : state.invoices.filter((inv) => inv.status === state.currentFilter);

  tbody.innerHTML = filtered.map((inv) => {
    const total = inv.baseFee + inv.arrears;
    let badgeClass = 'status-pill-pending';
    if (inv.status === 'Overdue') badgeClass = 'status-pill-overdue';
    if (inv.status === 'Verified') badgeClass = 'status-pill-paid';

    const actionBtn = inv.status === 'Pending Review'
      ? `<button onclick="openReceiptModal('${inv.id}')" class="text-xs font-semibold bg-brand-500 hover:bg-brand-600 text-white px-3 py-1.5 rounded-lg transition-colors">Inspect Slip</button>`
      : inv.status === 'Overdue'
        ? `<button onclick="showToast('WhatsApp overdue reminder sent to ${inv.resident}')" class="text-xs font-semibold bg-navy hover:bg-slate-800 text-white px-3 py-1.5 rounded-lg transition-colors">Send Reminder</button>`
        : `<span class="text-xs text-slate-400 font-medium">Cleared</span>`;

    return `
      <tr class="hover:bg-slate-50/80 transition-colors">
        <td class="px-4 py-3">
          <div class="font-semibold text-navy">${inv.unit}</div>
          <div class="text-xs text-slate-500">${inv.resident}</div>
        </td>
        <td class="px-4 py-3 font-mono text-xs text-slate-600">Rs. ${inv.baseFee.toLocaleString()}</td>
        <td class="px-4 py-3 font-mono text-xs ${inv.arrears > 0 ? 'text-red-600 font-semibold' : 'text-slate-400'}">
          Rs. ${inv.arrears.toLocaleString()}
        </td>
        <td class="px-4 py-3 font-mono text-xs font-bold text-navy">Rs. ${total.toLocaleString()}</td>
        <td class="px-4 py-3">
          <span class="status-pill ${badgeClass}">${inv.status}</span>
        </td>
        <td class="px-4 py-3 text-right">${actionBtn}</td>
      </tr>
    `;
  }).join('');
}

function openReceiptModal(invId) {
  const inv = state.invoices.find((i) => i.id === invId);
  if (!inv) return;

  const modalBody = document.getElementById('receipt-modal-body');
  modalBody.innerHTML = `
    <div class="p-4 rounded-lg bg-brand-50 border border-brand-100 space-y-2">
      <div class="flex items-center justify-between">
        <span class="text-xs font-bold uppercase tracking-wider text-brand-600">Submitted Transfer Slip</span>
        <span class="text-[11px] font-semibold bg-brand-500 text-white px-2 py-0.5 rounded-full">Account Matched</span>
      </div>
      <div class="grid grid-cols-2 gap-3 pt-1 text-xs">
        <div><span class="text-slate-500 block">Resident</span><strong class="text-navy">${inv.resident} (${inv.unit})</strong></div>
        <div><span class="text-slate-500 block">Bank / Channel</span><strong class="text-navy">${inv.bank}</strong></div>
        <div><span class="text-slate-500 block">Reference ID</span><strong class="font-mono text-navy">${inv.txId}</strong></div>
        <div><span class="text-slate-500 block">Amount</span><strong class="font-mono text-brand-600 text-sm">Rs. ${inv.submittedAmount.toLocaleString()}</strong></div>
      </div>
    </div>
    <p class="text-xs text-slate-500">
      Approving this payment marks the resident's dues as <strong>Verified</strong> and automatically sends a confirmation receipt to <strong>${inv.phone}</strong> on WhatsApp.
    </p>
    <div class="flex justify-end gap-2.5 pt-2">
      <button onclick="closeReceiptModal()" class="px-4 py-2 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50">Cancel</button>
      <button onclick="approveReceipt('${inv.id}')" class="px-4 py-2 rounded-lg bg-brand-500 hover:bg-brand-600 text-xs font-semibold text-white shadow-sm">
        Approve &amp; Mark Verified
      </button>
    </div>
  `;
  document.getElementById('receipt-modal').classList.remove('hidden');
}

function closeReceiptModal() {
  document.getElementById('receipt-modal').classList.add('hidden');
}

function approveReceipt(invId) {
  const inv = state.invoices.find((i) => i.id === invId);
  if (!inv) return;

  inv.status = 'Verified';
  inv.arrears = 0;

  closeReceiptModal();
  renderInvoices();
  renderOverview();
  showToast(`Verified Rs. ${inv.submittedAmount.toLocaleString()} for ${inv.unit} & sent WhatsApp receipt!`);
}

function renderComplaints() {
  const container = document.getElementById('complaints-list');
  container.innerHTML = state.complaints.map((c) => {
    const isResolved = c.status === 'resolved';
    return `
      <div class="p-4 rounded-lg border ${isResolved ? 'bg-slate-50 border-slate-200 opacity-75' : 'bg-white border-surface-border'} flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div class="space-y-1">
          <div class="flex flex-wrap items-center gap-2">
            <span class="font-mono text-xs font-bold text-navy bg-slate-100 px-2 py-0.5 rounded border border-slate-200">${c.id}</span>
            <span class="text-xs font-semibold text-brand-600 bg-brand-50 px-2 py-0.5 rounded border border-brand-100">${c.category}</span>
          </div>
          <p class="text-sm font-medium text-slate-800">${escapeHtml(c.description)}</p>
          <div class="text-xs text-slate-500">${c.building} - Unit ${c.unit} (${c.resident})</div>
        </div>
        <div class="shrink-0">
          ${isResolved
            ? `<span class="status-pill status-pill-paid">✓ Resolved</span>`
            : `<button onclick="resolveComplaint('${c.id}')" class="text-xs font-semibold bg-brand-500 hover:bg-brand-600 text-white px-3.5 py-2 rounded-lg transition-colors">Mark Resolved</button>`
          }
        </div>
      </div>
    `;
  }).join('');
}

function resolveComplaint(ticketId) {
  const ticket = state.complaints.find((c) => c.id === ticketId);
  if (!ticket) return;
  ticket.status = 'resolved';
  renderOverview();
  renderComplaints();
  showToast(`Ticket ${ticketId} resolved — WhatsApp confirmation sent to ${ticket.resident}!`);
}

function renderPolls() {
  const grid = document.getElementById('polls-grid');
  grid.innerHTML = state.polls.map((poll) => {
    const optionsHtml = poll.options.map((opt, idx) => {
      const pct = Math.round((opt.votes / poll.totalVotes) * 100);
      return `
        <button onclick="castDemoVote('${poll.id}', ${idx})" class="w-full text-left group">
          <div class="flex justify-between text-xs font-medium text-slate-700 mb-1">
            <span class="group-hover:text-brand-600 transition-colors">${opt.label}</span>
            <span class="font-mono font-semibold text-navy">${pct}% (${opt.votes})</span>
          </div>
          <div class="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
            <div class="h-full bg-brand-500 group-hover:bg-brand-600 rounded-full transition-all duration-500" style="width: ${pct}%"></div>
          </div>
        </button>
      `;
    }).join('');

    return `
      <div class="p-5 rounded-lg border border-surface-border bg-white space-y-4">
        <div class="flex items-start justify-between gap-2">
          <div>
            <h4 class="font-bold text-sm text-navy">${poll.title}</h4>
            <span class="text-[11px] text-slate-400">${poll.deadline} • ${poll.totalVotes} units voted</span>
          </div>
          <span class="status-pill status-pill-paid">Active</span>
        </div>
        <div class="space-y-3">${optionsHtml}</div>
        <div class="text-[11px] text-slate-400 pt-1">Click any option to simulate a 1-unit-1-vote WhatsApp ballot</div>
      </div>
    `;
  }).join('');
}

function castDemoVote(pollId, optIdx) {
  const poll = state.polls.find((p) => p.id === pollId);
  if (!poll) return;
  poll.options[optIdx].votes += 1;
  poll.totalVotes += 1;
  renderPolls();
  showToast(`Vote recorded for "${poll.options[optIdx].label}" (1-vote-per-unit enforced)`);
}

// ----------------------------------------------------------------------------
// 4. PRICING ESTIMATOR
// ----------------------------------------------------------------------------
function updatePricing() {
  const units = parseInt(document.getElementById('pricing-units').value, 10);
  const rate = units >= 300 ? 200 : units >= 150 ? 250 : 300;
  const total = units * rate;

  document.getElementById('pricing-units-display').textContent = `${units} Units`;
  document.getElementById('pricing-total').textContent = `Rs. ${total.toLocaleString()}`;
  document.getElementById('pricing-per-unit').textContent = `Rs. ${rate} / unit / month`;
}

// ----------------------------------------------------------------------------
// 5. MODALS, NAVIGATION & UTILITIES
// ----------------------------------------------------------------------------
function toggleMobileMenu() {
  document.getElementById('mobile-menu').classList.toggle('hidden');
}

const bookingEndpoint = '/api/booking';
const bookingStorageKey = 'hamsayaa-booking-attempt';
let bookingAttempt;
let bookingWidget;
let bookingToken = '';
let bookingBusy = false;
let bookingComplete = false;

function bookingError(message) {
  const error = document.getElementById('booking-error');
  error.textContent = message;
  error.classList.toggle('hidden', !message);
}

async function initializeBookingForm() {
  try {
    const response = await fetch(bookingEndpoint, { cache: 'no-store', signal: AbortSignal.timeout(10000) });
    const config = await response.json();
    if (!response.ok || !config.site_key) throw new Error();
    await new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=onBookingTurnstileLoad';
      const timer = window.setTimeout(() => {
        script.remove();
        reject(new Error('Turnstile did not load in time'));
      }, 12000);
      window.onBookingTurnstileLoad = () => {
        window.clearTimeout(timer);
        resolve();
      };
      script.onerror = () => {
        window.clearTimeout(timer);
        reject(new Error('Turnstile could not be downloaded'));
      };
      document.head.append(script);
    });
    bookingWidget = window.turnstile.render('#booking-challenge', {
      sitekey: config.site_key, action: 'booking', size: 'flexible',
      callback: token => { bookingToken = token; bookingError(''); },
      'expired-callback': () => { bookingToken = ''; },
      'error-callback': code => {
        bookingToken = '';
        console.warn('Booking spam check failed:', code);
        bookingError('The spam check did not load. Refresh the page to try again.');
        return true;
      },
    });
    document.getElementById('booking-submit').disabled = false;
  } catch (error) {
    console.warn('Could not initialize the booking form:', error);
    bookingError('Online booking is unavailable right now. Please use the contact email on this page.');
  }
}

async function bookingKey(details) {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(details)));
  const fingerprint = Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
  try { bookingAttempt ||= JSON.parse(sessionStorage.getItem(bookingStorageKey)); } catch { /* Storage can be disabled. */ }
  if (bookingAttempt?.fingerprint !== fingerprint) bookingAttempt = { fingerprint, key: crypto.randomUUID() };
  try { sessionStorage.setItem(bookingStorageKey, JSON.stringify(bookingAttempt)); } catch { /* Retain the in-page retry key. */ }
  return bookingAttempt.key;
}

async function submitContactForm(event) {
  event.preventDefault();
  if (bookingBusy || bookingComplete) return;
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  if (!bookingToken) {
    bookingError('Complete the spam check before submitting.');
    return;
  }
  const formData = new FormData(form);
  const value = name => String(formData.get(name) ?? '').trim();
  const phone = value('phone');
  if (!/^\+?[0-9 ()-]+$/.test(phone) || !/^\d{7,15}$/.test(phone.replace(/\D/g, ''))) {
    bookingError('Enter a valid phone number with 7 to 15 digits.');
    form.elements.phone.focus();
    return;
  }
  const details = {
    name: value('name'), email: value('email'), phone, society: value('society'), location: value('location'),
    role: value('role') || null, unit_count: value('unit_count') ? Number(value('unit_count')) : null,
    requirements: value('requirements'),
  };
  const button = document.getElementById('booking-submit');
  const label = document.getElementById('booking-submit-label');
  bookingBusy = true;
  button.disabled = true;
  form.setAttribute('aria-busy', 'true');
  label.textContent = 'Submitting…';
  bookingError('');
  try {
    const key = await bookingKey(details);
    const response = await fetch(bookingEndpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      body: JSON.stringify({ ...details, turnstile_token: bookingToken }),
      signal: AbortSignal.timeout(15000),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      bookingError(result.message || 'We could not confirm your request. Try submitting again.');
      return;
    }
    if (result.accepted !== true || !/^HS-[A-F0-9]{32}$/.test(result.reference)) throw new Error();
    bookingComplete = true;
    document.getElementById('booking-reference').textContent = result.reference;
    form.classList.add('hidden');
    const success = document.getElementById('contact-success');
    success.classList.remove('hidden');
    success.focus();
  } catch {
    bookingError('We could not confirm your request. Check your connection and try again with the same details.');
  } finally {
    bookingToken = '';
    if (!bookingComplete) window.turnstile.reset(bookingWidget);
    bookingBusy = false;
    form.removeAttribute('aria-busy');
    button.disabled = false;
    label.textContent = 'Request Society Demo';
  }
}

function resetContactForm() {
  const form = document.getElementById('contact-form');
  form.reset();
  bookingComplete = false;
  bookingAttempt = undefined;
  try { sessionStorage.removeItem(bookingStorageKey); } catch { /* Storage can be disabled. */ }
  window.turnstile.reset(bookingWidget);
  document.getElementById('contact-success').classList.add('hidden');
  form.classList.remove('hidden');
  form.elements.society.focus();
}

void initializeBookingForm();

let toastTimer;
function showToast(msg) {
  const toast = document.getElementById('toast');
  document.getElementById('toast-msg').textContent = msg;
  toast.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.add('hidden');
  }, 3500);
}

function escapeHtml(str) {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
