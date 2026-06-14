// app.js - Complete Stable Version 2.0 (Clean Architecture)
let ws = null;
let statusInterval = null;

// DOM Elements
const pgmElement = document.getElementById('pgmInput');
const pvwElement = document.getElementById('pvwInput');
const vmixStatusElement = document.getElementById('vmixConnectionStatus');
const vmixEndpointElement = document.getElementById('vmixEndpoint');
const statusDot = document.querySelector('#connectionStatus .status-dot');
const statusTextSpan = document.getElementById('statusText');

// ========================================================
// 🟢 จุดสตาร์ทเครื่องหลัก (DOMContentLoaded) - จัดระเบียบเนี๊ยบ 100%
// ========================================================
document.addEventListener('DOMContentLoaded', () => {
    console.log('vMix Control Gateway starting...');
    
    // 1. ควบคุมสเกลขนาดหน้าจอสำหรับจอจิ๋ว 3.5 นิ้ว
    if (screen.width <= 480) {
        let viewport = document.querySelector('meta[name=viewport]');
        if (viewport) {
            viewport.setAttribute('content', 'width=960, initial-scale=0.5');
        }
    }
    
    // 2. เรียกใช้งานระบบรากฐานตามลำดับความปลอดภัย
    initTabs();
    initMasterControls();
    loadConfig();
    loadDetailedStatus();
    startStatusRefresh();
    initWebSocket();
    getPiInfo();
    renderSMCMixerSurface(); // ปลดล็อกวาดหน้าตามิกเซอร์จำลอง 8 ช่องให้สมบูรณ์
});

// Tab Switching
function initTabs() {
    const tabBtns = document.querySelectorAll('.tab-btn');
    const tabContents = document.querySelectorAll('.tab-content');
    
    tabBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            const tabId = btn.dataset.tab;
            tabBtns.forEach(b => b.classList.remove('active'));
            tabContents.forEach(content => content.classList.remove('active'));
            btn.classList.add('active');
            
            const targetContent = document.getElementById(tabId);
            if (targetContent) {
                targetContent.classList.add('active');
            }
            
            if (tabId === 'input-control') {
                loadDetailedStatus();
            }
        });
    });
}

// Master Controls
function initMasterControls() {
    document.getElementById('masterCut')?.addEventListener('click', () => sendCommand('/api/vmix/cut', 'POST'));
    document.getElementById('masterFade')?.addEventListener('click', () => sendCommand('/api/vmix/transition/fade', 'POST'));
    document.getElementById('masterFtb')?.addEventListener('click', () => sendCommand('/api/vmix/ftb/toggle', 'POST'));
    document.getElementById('masterQuickPlay')?.addEventListener('click', () => sendCommand('/api/vmix/quickplay', 'POST'));
    
    document.getElementById('recStart')?.addEventListener('click', () => sendCommand('/api/vmix/recording/start', 'POST'));
    document.getElementById('recStop')?.addEventListener('click', () => sendCommand('/api/vmix/recording/stop', 'POST'));
    document.getElementById('recToggle')?.addEventListener('click', () => sendCommand('/api/vmix/recording/toggle', 'POST'));
    
    document.getElementById('transportPlay')?.addEventListener('click', () => sendCommand('/api/vmix/transport/play_program', 'POST'));
    document.getElementById('transportPause')?.addEventListener('click', () => sendCommand('/api/vmix/transport/pause_program', 'POST'));
    document.getElementById('transportRestart')?.addEventListener('click', () => sendCommand('/api/vmix/transport/restart_program', 'POST'));
    
    document.getElementById('reconnectBtn')?.addEventListener('click', async () => {
        await sendCommand('/api/vmix/reconnect', 'POST');
        showToast('Reconnecting...', 'info');
        setTimeout(() => loadDetailedStatus(), 500);
    });
    
    document.getElementById('streamStart')?.addEventListener('click', () => {
        sendCommand('/api/vmix/streaming/start', 'POST');
    });
    
    document.getElementById('streamStop')?.addEventListener('click', () => {
        sendCommand('/api/vmix/streaming/stop', 'POST');
    });
}

// Send API Command
async function sendCommand(endpoint, method = 'POST', body = null) {
    try {
        const options = { method, headers: { 'Content-Type': 'application/json' } };
        if (body) options.body = JSON.stringify(body);
        const response = await fetch(endpoint, options);
        const result = await response.json();
        if (response.ok) {
            showToast('Command sent', 'success');
        } else {
            showToast('Command failed: ' + (result.detail || 'Error'), 'error');
        }
        return result;
    } catch (error) {
        showToast('Network error', 'error');
        console.error(error);
    }
}

// Load Detailed Status
async function loadDetailedStatus() {
    try {
        const response = await fetch('/api/status/detailed');
        const data = await response.json();
        
        updateConnectionUI(data.connected);
        
        const settingsConnStatus = document.getElementById('settingsConnectionStatus');
        const settingsVmixEndpoint = document.getElementById('settingsVmixEndpoint');
        if (settingsConnStatus) {
            settingsConnStatus.textContent = data.connected ? 'Connected' : 'Disconnected';
            settingsConnStatus.style.color = data.connected ? '#00ff00' : '#ff4444';
        }
        if (settingsVmixEndpoint && data.vmix_ip) {
            settingsVmixEndpoint.textContent = `${data.vmix_ip}:8099`;
        }
        
        const grid = document.getElementById('inputGrid');
        
        if (data.connected) {
            document.querySelectorAll('.master-control button').forEach(btn => {
                btn.disabled = false;
                btn.style.opacity = '1';
                btn.style.cursor = 'pointer';
            });
            
            if (pgmElement) pgmElement.textContent = data.program || `Input ${data.program_number}`;
            if (pvwElement) pvwElement.textContent = data.preview || `Input ${data.preview_number}`;
            
            if (!data.inputs || data.inputs.length === 0) {
                if (grid) {
                    grid.innerHTML = '<div class="loading-message"><span class="icon">🔄</span><p>Loading inputs from vMix...</p></div>';
                }
            } else {
                renderInputCards(data.inputs, data.program_number, data.preview_number, data.overlays || {});
            }
        } else {
            document.querySelectorAll('.master-control button').forEach(btn => {
                btn.disabled = true;
                btn.style.opacity = '0.5';
                btn.style.cursor = 'not-allowed';
            });
            
            if (pgmElement) pgmElement.textContent = '-';
            if (pvwElement) pvwElement.textContent = '-';
            
            if (grid) {
                grid.innerHTML = `
                    <div class="disconnected-message">
                        <span class="icon">🔌</span>
                        <h3>vMix Disconnected</h3>
                        <p>Waiting for vMix to reconnect...</p>
                        <button class="btn-refresh" id="manualReconnectBtn">🔄 Try Reconnect</button>
                    </div>
                `;
                const reconnectBtn = document.getElementById('manualReconnectBtn');
                if (reconnectBtn) {
                    reconnectBtn.addEventListener('click', () => { testConnection(); });
                }
            }
        }
    } catch (error) {
        console.error('Failed to load status:', error);
        updateConnectionUI(false);
        const grid = document.getElementById('inputGrid');
        if (grid) {
            grid.innerHTML = '<div class="loading-message"><span class="icon">❌</span><p>Error loading status</p></div>';
        }
    }
}
	
// Render Input Cards
function renderInputCards(inputs, pgmNumber, pvwNumber, overlays = {}) {
    const grid = document.getElementById('inputGrid');
    if (!grid) return;
    
    if (!inputs || inputs.length === 0) {
        grid.innerHTML = '<div class="loading">No inputs found</div>';
        return;
    }
    
    grid.innerHTML = inputs.map(input => {
        const isPgm = String(input.number) === String(pgmNumber);
        const isPvw = String(input.number) === String(pvwNumber);
        
        const activeOverlays = [];
        for (let i = 1; i <= 4; i++) {
            if (overlays[i] && String(overlays[i]) === String(input.number)) {
                activeOverlays.push(`OV${i}`);
            }
        }
        const hasOverlay = activeOverlays.length > 0;
        
        let statusClass = 'idle';
        let statusText = 'IDLE';
        let statusColor = '#666';
        
        if (isPgm) {
            statusClass = 'pgm'; statusText = 'PGM'; statusColor = '#ff0000';
        } else if (isPvw) {
            statusClass = 'pvw'; statusText = 'PVW'; statusColor = '#00ff00';
        } else if (input.state === 'Paused') {
            statusClass = 'que'; statusText = 'QUE'; statusColor = '#ff8800';
        }
        
		const isColorBars = input.title === 'Colour Bars' || input.title.includes('Colour');
		const isImage = input.type === 'Image' || input.title.toLowerCase().includes('.jpg') || input.title.toLowerCase().includes('.png');
		const isTitle = input.type === 'Title' || input.title === 'Title';
		const isPowerPoint = input.type === 'PowerPoint';
		const hasAudio = !isColorBars && !isImage && !isTitle && !isPowerPoint && input.volume !== undefined && input.volume !== null;
		
        const isPlaying = input.state === 'Running';
        const playPauseIcon = isPlaying ? '⏸️' : '▶️';
        const playPauseText = isPlaying ? 'Pause' : 'Play';
        
        const isLoop = input.loop === 'True';
        const loopClass = isLoop ? 'active' : '';
        const loopIcon = isLoop ? '🔁 ON' : '🔁 OFF';
        
        const isMuted = input.muted === true;
        let audioClass = '';
        let audioIcon = '';
        let audioDisabled = false;
				
        if (!hasAudio) {
            audioClass = 'no-audio'; audioIcon = '🔇 No Audio'; audioDisabled = true;
        } else if (isMuted) {
            audioClass = 'muted'; audioIcon = '🔇 Muted'; audioDisabled = false;
        } else {
            audioClass = 'active'; audioIcon = '🔊 Active'; audioDisabled = false;
        }
        
        const ov1Class = overlays['1'] === String(input.number) ? 'active' : '';
        const ov2Class = overlays['2'] === String(input.number) ? 'active' : '';
        const ov3Class = overlays['3'] === String(input.number) ? 'active' : '';
        const ov4Class = overlays['4'] === String(input.number) ? 'active' : '';
        
        return `
            <div class="input-card ${statusClass}" data-id="${input.number}" style="border-top: 3px solid ${statusColor};">
                <div class="card-header">
                    <span class="input-number">${input.number}</span>
                    <span class="input-title" title="${input.title}">${input.shortTitle || input.title}</span>
                    <div>
                        <span class="status-badge ${statusClass}" style="background:${statusColor};">${statusText}</span>
                        <button class="btn-close" data-id="${input.number}">✖</button>
                    </div>
                </div>
                <div class="video-placeholder">
                    🎥 Input ${input.number}
                    <span class="state-indicator" style="margin-left:8px;">${input.state}</span>
                    ${hasOverlay ? `<span class="overlay-badge" style="background:#ff8800; padding:2px 6px; border-radius:10px; font-size:0.7rem;">📺 ${activeOverlays.join(',')}</span>` : ''}
                </div>
                <div class="card-row">
                    <button class="btn-quickplay" data-id="${input.number}">QuickPlay</button>
                    <button class="btn-cut" data-id="${input.number}">Cut</button>
                    <button class="btn-loop ${loopClass}" data-id="${input.number}">${loopIcon}</button>
                    <button class="btn-playpause" data-id="${input.number}">${playPauseIcon} ${playPauseText}</button>
                </div>
                <div class="card-row">
                    <button class="btn-ov1 ${ov1Class}" data-id="${input.number}" data-overlay="1">OV1</button>
                    <button class="btn-ov2 ${ov2Class}" data-id="${input.number}" data-overlay="2">OV2</button>
                    <button class="btn-ov3 ${ov3Class}" data-id="${input.number}" data-overlay="3">OV3</button>
                    <button class="btn-ov4 ${ov4Class}" data-id="${input.number}" data-overlay="4">OV4</button>
                </div>
                <div class="card-row">
                    <button class="btn-audio ${audioClass}" data-id="${input.number}" ${audioDisabled ? 'disabled' : ''}>${audioIcon}</button>
                </div>
            </div>
        `;
    }).join('');
    
    attachCardEvents();
}

// Attach Button Events
function attachCardEvents() {
    document.querySelectorAll('.btn-quickplay').forEach(btn => {
        btn.addEventListener('click', () => { sendCommand(`/api/vmix/quickplay?input=${btn.dataset.id}`, 'POST'); });
    });
    document.querySelectorAll('.btn-cut').forEach(btn => {
        btn.addEventListener('click', () => { sendCommand(`/api/vmix/cut?input=${btn.dataset.id}`, 'POST'); });
    });
    document.querySelectorAll('.btn-loop').forEach(btn => {
        btn.addEventListener('click', () => {
            sendCommand(`/api/vmix/loop?input=${btn.dataset.id}`, 'POST');
            setTimeout(() => loadDetailedStatus(), 500);
        });
    });
    document.querySelectorAll('.btn-playpause').forEach(btn => {
        btn.addEventListener('click', () => {
            sendCommand(`/api/vmix/playpause?input=${btn.dataset.id}`, 'POST');
            setTimeout(() => loadDetailedStatus(), 500);
        });
    });
    for (let i = 1; i <= 4; i++) {
        document.querySelectorAll(`.btn-ov${i}`).forEach(btn => {
            btn.addEventListener('click', () => {
                sendCommand(`/api/vmix/overlay/${i}?input=${btn.dataset.id}`, 'POST');
                setTimeout(() => loadDetailedStatus(), 500);
            });
        });
    }
	document.querySelectorAll('.btn-audio').forEach(btn => {
		btn.addEventListener('click', () => { sendCommand(`/api/vmix/audio/toggle?input=${btn.dataset.id}`, 'POST'); });
	});
}

// Auto refresh
function startStatusRefresh() {
    if (statusInterval) clearInterval(statusInterval);
    statusInterval = setInterval(() => { loadDetailedStatus(); }, 2000);
}

// Load Config
async function loadConfig() {
    try {
        const response = await fetch('/api/config');
        const config = await response.json();
        
        const ipInput = document.getElementById('vmixIp');
        const portInput = document.getElementById('vmixPort');
        const heartbeatInput = document.getElementById('heartbeatInterval');
        const autoReconnectCheck = document.getElementById('autoReconnect');
        
        if (ipInput) ipInput.value = config.vmix_ip;
        if (portInput) portInput.value = config.vmix_port;
        if (heartbeatInput) heartbeatInput.value = config.heartbeat_interval;
        if (autoReconnectCheck) autoReconnectCheck.checked = config.auto_reconnect;
    } catch (error) {
        console.error('Failed to load config:', error);
    }
}

// Save Settings
async function saveSettings(e) {
    if (e) e.preventDefault();
    const settings = {
        ip: document.getElementById('vmixIp').value,
        port: parseInt(document.getElementById('vmixPort').value),
        heartbeat_interval: parseInt(document.getElementById('heartbeatInterval').value),
        auto_reconnect: document.getElementById('autoReconnect').checked
    };
    try {
        await fetch('/api/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(settings)
        });
        showToast('Settings saved! Reconnecting...', 'success');
        setTimeout(() => loadDetailedStatus(), 1000);
    } catch (error) { showToast('Failed to save settings', 'error'); }
}

// Test Connection
async function testConnection() {
    showToast('Testing connection...', 'info');
    try {
        const response = await fetch('/api/test-connection', { method: 'POST' });
        const result = await response.json();
        if (result.connected) {
            showToast(`Connected successfully`, 'success');
            loadDetailedStatus();
        } else { showToast('Connection failed', 'error'); }
    } catch (error) { showToast('Connection test error', 'error'); }
}

// WebSocket Connection Lifecycle - V4.3 Perfect Sync Version
function initWebSocket() {
    if (ws && ws.readyState === WebSocket.OPEN) return;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    
    console.log('🔄 กำลังเชื่อมต่อท่อ WebSocket ไปที่:', wsUrl);
    ws = new WebSocket(wsUrl);
    
    ws.onopen = () => { 
        console.log('🟢 WebSocket connected successfully (ท่อเปิดสัญญานสำเร็จ)'); 
        updateConnectionUI(true); 
        
        const smcStatus = document.getElementById('smcBluetoothStatus');
        if (smcStatus) {
            smcStatus.textContent = 'ONLINE (STABLE)';
            smcStatus.style.color = '#00ff00';
        }
    };	
    
    ws.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);
            if (data.type === 'connection_status') {
                updateConnectionUI(data.connected, data.host, data.port);
                loadDetailedStatus();
                return;
            }
            
            if (data.type === 'smc_midi') {
                const ch = (data.channel !== undefined) ? data.channel : data.ch;
                
                const valPercent = (data.value_percent !== undefined) ? data.value_percent : 0;
                const midiVal = (data.midi_value !== undefined) ? data.midi_value : Math.round((valPercent / 100) * 127);

                if (data.control_type === 'fader') {
                    updateSMCFaderUI(ch, valPercent);
                } 
                else if (data.control_type === 'knob') {
                    updateSMCKnobUI(ch, midiVal);
                }
                else if (data.control_type === 'button') {
                    let rawBtn = data.button_type;
                    
                    if (!rawBtn && data.midi_value !== undefined) {
                        const noteNum = data.midi_value;
                        if (16 <= noteNum && noteNum <= 23) rawBtn = "M";
                        else if (8 <= noteNum && noteNum <= 15) rawBtn = "S";
                        else if (0 <= noteNum && noteNum <= 7) rawBtn = "R";
                    }
                    
                    const map = { '0': 'M', '1': 'S', '2': 'R', '3': '⬜' };
                    const btnLetter = map[rawBtn] || String(rawBtn).toUpperCase(); 
                    
                    const btn = document.getElementById(`smcBtn${btnLetter}_${ch}`);
                    if (btn) {
                        const cls = `${btnLetter.toLowerCase()}-active`;
                        const isBtnOn = (data.is_pressed === true || data.is_pressed === 'true' || data.is_pressed === 'True' || valPercent > 0 || midiVal > 0);
                        
                        if (isBtnOn) { 
                            btn.classList.add(cls); 
                        } else { 
                            btn.classList.remove(cls); 
                        }
                    }
                }
                
                const smcStatus = document.getElementById('smcBluetoothStatus');
                if (smcStatus) {
                    smcStatus.textContent = 'ONLINE (STABLE)';
                    smcStatus.style.color = '#00ff00';
                }
            }
        } catch(e) { 
            console.error("WebSocket message error:", e); 
        }
    }; // 👈 ปิดบล็อก ws.onmessage ให้ถูกต้องเข้าล็อกตรงระเบียบ
    
    // ⚡ ส่วนท้ายมหาเสถียรที่ขาดหายไป นำกลับมาต่อสายรายงานความจริงให้หน้าจอรับรู้
    ws.onclose = () => { 
        console.log('🔴 ท่อ WebSocket ขาดสาย! กำลังเตรียมเชื่อมต่อใหม่...');
        const smcStatus = document.getElementById('smcBluetoothStatus');
        if (smcStatus) {
            smcStatus.textContent = 'OFFLINE (RECONNECTING...)';
            smcStatus.style.color = '#ff4444';
        }
        setTimeout(initWebSocket, 2000); 
    };
    
    ws.onerror = (error) => { 
        console.error('WebSocket error detected:', error); 
    };
}

function updateConnectionUI(connected, host, port) {
    const settingsConnStatus = document.getElementById('settingsConnectionStatus');
    const settingsVmixEndpoint = document.getElementById('settingsVmixEndpoint');
    const endpointText = host && port ? `${host}:${port}` : '';

    if (connected) {
        if (statusDot) statusDot.className = 'status-dot online';
        if (statusTextSpan) statusTextSpan.textContent = 'Connected to vMix';
        if (vmixStatusElement) {
            vmixStatusElement.textContent = 'Connected';
            vmixStatusElement.className = 'status-value online';
        }
        if (settingsConnStatus) {
            settingsConnStatus.textContent = 'Connected';
            settingsConnStatus.style.color = '#00ff00';
        }
        if (settingsVmixEndpoint && endpointText) {
            settingsVmixEndpoint.textContent = endpointText;
        }
    } else {
        if (statusDot) statusDot.className = 'status-dot offline';
        if (statusTextSpan) statusTextSpan.textContent = 'Disconnected';
        if (vmixStatusElement) {
            vmixStatusElement.textContent = 'Disconnected';
            vmixStatusElement.className = 'status-value offline';
        }
        if (settingsConnStatus) {
            settingsConnStatus.textContent = 'Disconnected';
            settingsConnStatus.style.color = '#ff4444';
        }
        if (settingsVmixEndpoint && endpointText) {
            settingsVmixEndpoint.textContent = endpointText;
        }
        if (pgmElement) pgmElement.textContent = '-';
        if (pvwElement) pvwElement.textContent = '-';
    }
}

async function getPiInfo() {
    const hostname = window.location.hostname;
    const settingsHostname = document.getElementById('settingsHostname');
    const settingsPiIp = document.getElementById('settingsPiIp');
    if (settingsHostname) settingsHostname.textContent = hostname;
    if (settingsPiIp) settingsPiIp.textContent = hostname;
}

function showToast(message, type = 'info') {
    let toast = document.getElementById('toast');
    if (!toast) {
        toast = document.createElement('div');
        toast.id = 'toast';
        toast.style.cssText = 'position:fixed;bottom:20px;right:20px;padding:12px 20px;border-radius:8px;color:white;font-size:0.9rem;z-index:1000;';
        document.body.appendChild(toast);
    }
    const colors = { success: '#4caf50', error: '#f44336', info: '#2196f3', warning: '#ff9800' };
    toast.style.backgroundColor = colors[type] || colors.info;
    toast.textContent = message;
    toast.style.display = 'block';
    setTimeout(() => { toast.style.display = 'none'; }, 3000);
}

document.getElementById('settingsForm')?.addEventListener('submit', saveSettings);
document.getElementById('testConnectionBtn')?.addEventListener('click', testConnection);

// ========================================================
// 🎛️ SMC MIXER SURFACE RENDERER
// ========================================================
function renderSMCMixerSurface() {
    const surface = document.getElementById('smcMixerSurface');
    if (!surface) return;
    let htmlContent = '';
    for (let ch = 0; ch < 8; ch++) {
        htmlContent += `
            <div class="mixer-channel" id="smcChannel_${ch}">
                <div class="smc-knob-dial" id="smcKnob_${ch}" style="transform: rotate(0deg);"></div>
                <span style="font-size: 0.6rem; color: #555; margin-bottom: 4px;">CH ${ch + 1}</span>
                <div class="smc-fader-track"><div class="smc-fader-handle" id="smcFader_${ch}" style="bottom: 0%;"></div></div>
                <div class="smc-btn-pad">
                    <button class="smc-pad" id="smcBtnM_${ch}" onclick="toggleSMCPadVisual(${ch}, 'M')">M</button>
                    <button class="smc-pad" id="smcBtnS_${ch}" onclick="toggleSMCPadVisual(${ch}, 'S')">S</button>
                    <button class="smc-pad" id="smcBtnR_${ch}" onclick="toggleSMCPadVisual(${ch}, 'R')">R</button>
                </div>
            </div>`;
    }
    surface.innerHTML = htmlContent;
}

function updateSMCFaderUI(channel, percentage) {
    const fader = document.getElementById(`smcFader_${channel}`);
    if (fader) { fader.style.bottom = `${Math.min(Math.max(percentage, 0), 100)}%`; }
}

function updateSMCKnobUI(channel, midiValue) {
    const knob = document.getElementById(`smcKnob_${channel}`);
    if (knob) { knob.style.transform = `rotate(${(midiValue / 127) * 270 - 135}deg)`; }
}

function toggleSMCPadVisual(channel, padType) {
    const btn = document.getElementById(`smcBtn${padType}_${channel}`);
    if (btn) { btn.classList.toggle(`${padType.toLowerCase()}-active`); }
}