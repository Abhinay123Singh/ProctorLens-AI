// Optional loopback integration check. Chrome uses generated media, never a physical camera.
// Start the synthetic browser workspace on port 8502 before running this script.
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const institutional = Boolean(process.env.PL_TEST_BROWSER_FIXTURE);
const benchmarkMinutes = process.env.PL_BROWSER_TEST_DURATION ? Number(process.env.PL_BROWSER_TEST_DURATION) : 0;
if (process.env.PL_BROWSER_TEST_DURATION && (!([1, 3, 5].includes(benchmarkMinutes)) || institutional)) {
    throw Error('Generated-camera measurements require a standalone trial of 1, 3 or 5 minutes');
}
const appUrl = process.env.PL_TEST_BROWSER_URL || 'http://127.0.0.1:8502';
if (!['127.0.0.1', 'localhost'].includes(new URL(appUrl).hostname)) {
    throw Error('Generated-camera checks require a loopback workspace');
}
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'proctorlens-fake-camera-'));
const chrome = spawn(process.env.PL_CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', [
    '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
    '--no-first-run', '--disable-gpu', '--disable-background-networking', 'about:blank',
], { windowsHide: true, stdio: 'ignore' });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let socket, serial = 0;
const pending = new Map();

async function until(label, probe, timeout = 45000) {
    const end = Date.now() + timeout;
    while (Date.now() < end) {
        if (await probe()) return;
        await sleep(300);
    }
    throw Error(label + ' timed out');
}

function cdp(method, params = {}) {
    return new Promise((resolve, reject) => {
        const id = ++serial;
        pending.set(id, { resolve, reject });
        socket.send(JSON.stringify({ id, method, params }));
    });
}

async function evaluate(expression) {
    const result = await cdp('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result.value;
}

const button = name => "Array.from(document.querySelectorAll('button')).find(b=>b.innerText.trim()===" + JSON.stringify(name) + ")";
const enabled = name => evaluate("Boolean(" + button(name) + " && !" + button(name) + ".disabled)");
async function click(name) {
    await until(name, () => enabled(name));
    await evaluate(button(name) + ".click()");
}

async function clickCameraControl(label, timeout = 45000) {
    const control = `Array.from(document.querySelectorAll('iframe')).map(f=>{
        try { return Array.from(f.contentDocument.querySelectorAll('button')).find(b=>!b.disabled && (b.textContent.trim().toLowerCase()===${JSON.stringify(label.toLowerCase())} ||
            b.textContent.trim().toLowerCase()===${JSON.stringify(label.toLowerCase().replace(' camera', ''))})); }
        catch { return null; }
    }).find(Boolean)`;
    await until(label, () => evaluate(`Boolean(${control})`), timeout);
    await evaluate(`(() => {
        const button = ${control};
        button.ownerDocument.defaultView.frameElement.scrollIntoView({block: 'center'});
        if (${JSON.stringify(label)} === 'Start camera') window.__plMedia.startClickedAt = performance.now();
        button.click();
    })()`);
}

async function media() {
    return evaluate("({tracks: window.__plMedia.tracks.map(t=>t.readyState), peers: window.__plMedia.peers.map(p=>p.connectionState)})");
}

async function videoCounters() {
    return evaluate(`(async () => {
        const stats = [...(await window.__plMedia.peers.at(-1).getStats()).values()];
        const out = stats.find(item => item.type === 'outbound-rtp' && item.kind === 'video');
        const incoming = stats.find(item => item.type === 'inbound-rtp' && item.kind === 'video');
        const {width, height} = window.__plMedia.tracks.at(-1).getSettings();
        return {width, height, time: incoming.timestamp, sent: out.bytesSent, received: incoming.bytesReceived,
                frames: incoming.framesDecoded, sentFrames: out.framesSent};
    })()`);
}

async function verifyShutdown(trackCount, peerCount) {
    await until('all browser camera tracks ended and peers closed', async () => {
        const state = await media();
        return state.tracks.length >= trackCount && state.peers.length >= peerCount &&
            state.tracks.every(s => s === 'ended') && state.peers.every(s => s === 'closed');
    }, 15000);
    const completion = institutional ? 'Examination report saved for authorized reviewers' : 'Download JSON report';
    await until('acknowledged shutdown and report', async () =>
        await evaluate(`document.body.innerText.includes('Camera stopped') && document.body.innerText.includes(${JSON.stringify(completion)})`));
    await until('return enabled', () => enabled(institutional ? 'Return to my examinations' : 'New browser trial'));
    console.log('PASS: local media tracks ended, peer connections closed, report available', await media());
}

async function openTrial() {
    await until('consent screen', () => evaluate("!!document.querySelector('input[type=checkbox]') && !!" + button('Start browser examination')));
    assert.equal(await enabled('Start browser examination'), false);
    // Use a one-minute trial to exercise the genuine automatic deadline.
    const numberInput = "document.querySelector('[data-testid=stNumberInput]')";
    if (!institutional) await until('trial duration', () => evaluate(`!!${numberInput}?.querySelector('input')`));
    const current = institutional ? 1 : await evaluate(numberInput + ".querySelector('input').value");
    const target = benchmarkMinutes || 1;
    for (let duration = Number(current); duration !== target;) {
        const step = duration < target ? 1 : -1;
        await evaluate(numberInput + ".querySelectorAll('button')[" + (step > 0 ? 1 : 0) + "].click()");
        duration += step;
        await until('duration changed', () => evaluate(numberInput + ".querySelector('input').value === " + JSON.stringify(String(duration))), 10000);
        await sleep(400);
    }
    await evaluate("document.querySelector('input[type=checkbox]').click()");
    if (!institutional && process.env.PL_BROWSER_TEST_REDUCED === '1') {
        await evaluate(`(() => {
            const checkbox = [...document.querySelectorAll('[data-testid="stCheckbox"]')]
                .find(el => el.innerText.includes('Lower camera bandwidth'))?.querySelector('input');
            if (!checkbox) throw Error('Reduced bandwidth control missing');
            if (!checkbox.checked) checkbox.click();
        })()`);
    }
    await click('Start browser examination');
    // A cold host downloads and loads the models before mounting the control.
    await clickCameraControl('Start camera', 180000);
}

async function startTrial() {
    await openTrial();
    await until('active examination', () => enabled('Calibrate'), 65000);
    await until('visible annotated stream', () => evaluate(`(() => {
        const iframe = document.querySelector('iframe[title*="webrtc"]');
        const video = iframe?.contentDocument?.querySelector('video');
        if (!video || video.videoWidth !== 1120 || video.paused || video.currentTime <= 0) return false;
        const canvas = document.createElement('canvas');
        canvas.width = 24;
        canvas.height = 8;
        const drawing = canvas.getContext('2d', {willReadFrequently: true});
        drawing.drawImage(video, 640, 0, 288, 64, 0, 0, canvas.width, canvas.height);
        return drawing.getImageData(0, 0, canvas.width, canvas.height).data.some((value, index) => index % 4 !== 3 && value > 45);
    })()`));
    await evaluate('window.__plMedia.firstAnnotatedMs = performance.now() - window.__plMedia.startClickedAt');
    assert.equal(await evaluate(`${button('Stop Examination')}.getBoundingClientRect().top <
        document.querySelector('iframe[title*="webrtc"]').getBoundingClientRect().top`), true);
    const state = await media();
    assert.ok(state.tracks.includes('live'), 'browser camera track must be live during monitoring');
    assert.ok(state.peers.includes('connected'), 'browser peer must be connected');
    return state;
}

async function annotatedFrames() {
    return evaluate(`Array.from(document.querySelectorAll('iframe')).map(f => {
        try {
            const video = f.contentDocument.querySelector('video');
            if (video?.videoWidth !== 1120 || video.paused) return 0;
            const bounds = f.getBoundingClientRect();
            if (bounds.bottom <= 0 || bounds.top >= innerHeight) f.scrollIntoView({block: 'center'});
            const counters = window.__plMedia.presentedFrames ||= new WeakMap();
            if (!counters.has(video)) {
                const counter = {frames: 0};
                const observe = () => {
                    if (!video.isConnected) return;
                    counter.frames++;
                    video.requestVideoFrameCallback(observe);
                };
                counters.set(video, counter);
                video.requestVideoFrameCallback(observe);
            }
            return counters.get(video).frames;
        } catch { return 0; }
    }).find(count => count > 0) || 0`);
}

async function checkPreviewRecovery() {
    const video = "document.querySelector('iframe[title*=webrtc]').contentDocument.querySelector('video')";
    await evaluate("document.querySelector('iframe[title*=webrtc]').scrollIntoView({block:'center'})");
    await evaluate(`void (window.__plMedia.preview = ${video})`);
    for (const [fault, trigger] of [
        ['paused playback', 'video.pause()'],
        ['detached media element', 'video.srcObject = null'],
    ]) {
        const before = await videoCounters();
        await evaluate(`(() => { const video = ${video}; ${trigger}; })()`);
        await until(`${fault} reproduces a blank or paused preview`, () => evaluate(
            `${video}.paused || !${video}.srcObject`), 1500);
        await until('annotated RTP keeps arriving while the preview is stalled', async () => {
            const counters = await videoCounters();
            return counters.received > before.received && counters.sent > before.sent;
        }, 2500);
        console.log(`Reproduced ${fault} with incoming and outgoing RTP on the same peer`);
        await until(`${fault} recovers on the same video element`, () => evaluate(
            `${video} === window.__plMedia.preview && !${video}.paused && ${video}.videoWidth === 1120`), 12000);
        const recovered = await annotatedFrames();
        await until('rendered frames advance', async () => (await annotatedFrames()) > recovered + 5, 6000);
        assert.deepEqual(await media(), {tracks: ['live'], peers: ['connected']});
        console.log(`PASS: ${fault} recovered on the existing peer while annotated RTP continued`);
    }
    await until('steady playback restores the recovery budget', () => evaluate(
        "document.querySelector('[data-camera-preview-status]')?.dataset.previewAttempts === '0'"), 14000);
    await evaluate(`${video}.pause()`);
    await until('automatic recovery budget resets after steady playback', () => evaluate(`!${video}.paused`), 6000);
    await evaluate(`(() => {
        const video = ${video};
        window.__plMedia.playPreview = video.play;
        window.__plMedia.previewAutoplay = video.autoplay;
        video.autoplay = false;
        video.play = () => Promise.reject(new Error('Simulated playback failure'));
        video.pause();
    })()`);
    await until('automatic retry budget ends with a visible manual control', () => evaluate(
        "document.querySelector('[data-camera-preview-status]:not([hidden]) button:not([hidden])') !== null"), 14000);
    assert.equal(await evaluate(`${video}.paused`), true);
    await evaluate(`(() => {
        const video = ${video};
        video.play = window.__plMedia.playPreview;
        video.autoplay = window.__plMedia.previewAutoplay;
    })()`);
    await click('Resume preview');
    await until('manual playback starts', () => evaluate(`!${video}.paused`), 6000);
    const manual = await annotatedFrames();
    await until('manual resume displays frames on the existing peer', async () => (await annotatedFrames()) > manual + 5, 6000);
    assert.deepEqual(await media(), {tracks: ['live'], peers: ['connected']});
    console.log('PASS: automatic retries stop at two and manual resume preserves the peer');
}

async function icePath() {
    return evaluate(`(async () => {
        const peers = window.__plMedia.peers;
        const stats = await peers.at(-1).getStats();
        const transport = Array.from(stats.values()).find(row => row.type === 'transport' && row.selectedCandidatePairId);
        const pair = transport && stats.get(transport.selectedCandidatePairId);
        if (!pair) return null;
        const local = stats.get(pair.localCandidateId);
        const remote = stats.get(pair.remoteCandidateId);
        return {local: local?.candidateType, remote: remote?.candidateType,
                protocol: local?.relayProtocol || local?.protocol};
    })()`);
}

async function checkFrameGap() {
    await evaluate(`(async () => {
        const media = window.__plMedia;
        media.sender = media.peers.at(-1).getSenders().find(sender => sender.track?.kind === 'video');
        media.heldTrack = media.sender.track;
        await media.sender.replaceTrack(null);
    })()`);
    await until('missing frames are visible', () => evaluate("document.body.innerText.includes('Camera frames stopped arriving')"), 8000);
    await evaluate('window.__plMedia.sender.replaceTrack(window.__plMedia.heldTrack)');
    const recovered = await annotatedFrames();
    await until('camera recovers on the same peer', async () => (await annotatedFrames()) > recovered + 5 &&
        await evaluate("!document.body.innerText.includes('Camera frames stopped arriving')"), 8000);
    console.log('PASS: temporary frame gap was shown and recovered on the same camera peer');
}

async function checkCameraStartupFailure(name, message) {
    await evaluate('window.__plMedia.startupError = ' + JSON.stringify({ name, message }));
    await openTrial();
    await until(name, () => evaluate(`Array.from(document.querySelectorAll('iframe')).some(frame => {
        try { return frame.contentDocument.body.innerText.includes(${JSON.stringify(message)}); }
        catch { return false; }
    })`));
    assert.equal(await enabled('Calibrate'), false);
    await click('Stop Examination');
    await until('failed trial can reset', () => enabled('New browser trial'));
    assert.ok(!(await media()).tracks.includes('live'));
    assert.equal(await evaluate('window.__plMedia.peers.every(peer => peer.localDescription === null)'), true);
    assert.equal(await enabled('Download JSON report'), false);
    await click('New browser trial');
    await until('failed component removed', () => evaluate('!document.querySelector(\'iframe[title*="webrtc"]\')'));
    await evaluate('window.__plMedia.peers = []');
    console.log(`PASS: ${name} leaves no report, live camera track or SDP offer and permits a retry`);
}

async function signIn() {
    const fixture = JSON.parse(fs.readFileSync(process.env.PL_TEST_BROWSER_FIXTURE, 'utf8').replace(/^\uFEFF/, ''));
    const put = (index, value) => evaluate(`(() => {
        const input = document.querySelectorAll('[data-testid=stTextInput] input')[${index}];
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, ${JSON.stringify(value)});
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new Event('change', {bubbles: true}));
    })()`);
    await until('login form', () => evaluate("document.querySelectorAll('[data-testid=stTextInput] input').length === 2"));
    await put(0, fixture.email);
    await put(1, fixture.password);
    await click('Sign in');
    await until('candidate workspace', () => evaluate("document.body.innerText.includes('My examinations')"));
}

async function run() {
    const portFile = path.join(profile, 'DevToolsActivePort');
    await until('Chrome debug port', () => fs.existsSync(portFile));
    const port = fs.readFileSync(portFile, 'utf8').split(/\r?\n/)[0];
    const tabs = await (await fetch('http://127.0.0.1:' + port + '/json')).json();
    socket = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
    socket.onmessage = event => {
        const msg = JSON.parse(event.data);
        if (process.env.PL_BROWSER_TEST_DEBUG === '1' && msg.method === 'Runtime.consoleAPICalled') {
            const args = msg.params.args;
            const label = args[0]?.value;
            if (label === 'connectionstatechange') {
                const state = args[1]?.value;
                if (['new', 'connecting', 'connected', 'disconnected', 'failed', 'closed'].includes(state)) {
                    console.log('Browser peer connection:', state);
                }
            }
        }
        if (!pending.has(msg.id)) return;
        const { resolve, reject } = pending.get(msg.id);
        pending.delete(msg.id);
        if (msg.error) reject(Error(msg.error.message)); else resolve(msg.result);
    };
    await cdp('Page.enable');
    await cdp('Runtime.enable');
    // Retain references in the top document so hiding/unmounting an iframe
    // cannot make a still-live camera track disappear from the assertion.
    await cdp('Page.addScriptToEvaluateOnNewDocument', { source: `(() => {
        try {
            const log=window.top.__plMedia ||= {tracks:[],peers:[]};
            const devices=navigator.mediaDevices;
            if(devices && devices.getUserMedia){
                const get=devices.getUserMedia.bind(devices);
                devices.getUserMedia=async (...args)=>{
                    if(log.startupError) throw new DOMException(log.startupError.message, log.startupError.name);
                    const stream=await get(...args);
                    log.tracks.push(...stream.getTracks());
                    return stream;
                };
            }
            if(window.RTCPeerConnection){
                window.RTCPeerConnection=new Proxy(window.RTCPeerConnection,{
                    construct(target,args){const peer=new target(...args);log.peers.push(peer);return peer;}
                });
            }
        } catch {}
    })()` });
    await cdp('Page.navigate', { url: appUrl });
    await until('media instrumentation', () => evaluate("Boolean(window.__plMedia)"), 15000);
    if (institutional) await signIn();
    if (process.env.PL_BROWSER_TEST_TURNIX_RETRY === '1') {
        await evaluate("window.__plMedia.startupError = {name:'NotAllowedError', message:'Test first-frame retry'}");
        await openTrial();
        assert.equal(await enabled('Calibrate'), false);
        await click('Retry camera connection');
        await until('alternate camera route', () => evaluate("document.body.innerText.includes('Camera route prepared')"), 15000);
        await evaluate('delete window.__plMedia.startupError');
        await clickCameraControl('Start camera', 8000);
        await until('replacement peer delivers camera frames', () => enabled('Calibrate'), 20000);
        const active = await media();
        assert.equal(active.tracks.length, 1);
        assert.ok(active.peers.slice(0, -1).every(state => state === 'closed'));
        assert.equal(await evaluate("window.__plMedia.peers.at(-1).getConfiguration().iceServers[0].username"), 'mock-turnix-1');
        const delivered = await annotatedFrames();
        await until('annotated frames advance after retry', async () => (await annotatedFrames()) > delivered + 5, 8000);
        if (process.env.PL_BROWSER_TEST_NETWORK_SAMPLE === '1') {
            const before = await videoCounters();
            await sleep(4000);
            const after = await videoCounters();
            const seconds = (after.time - before.time) / 1000;
            console.log('Generated loopback video during a four-second sample', {
                width: after.width, height: after.height,
                outgoingKbps: Math.round((after.sent - before.sent) * 8 / seconds / 1000),
                annotatedKbps: Math.round((after.received - before.received) * 8 / seconds / 1000),
                annotatedFps: Math.round((after.frames - before.frames) / seconds * 10) / 10,
            });
        }
        await click('Stop Examination');
        await verifyShutdown(active.tracks.length, active.peers.length);
        console.log('PASS: first-frame retry reused valid mock Turnix credentials, restored the preview and closed media');
        return;
    }
    if (!institutional && process.env.PL_BROWSER_TEST_STARTUP_FAILURES === '1') {
        await checkCameraStartupFailure('NotAllowedError', 'Test permission denied');
        await checkCameraStartupFailure('NotFoundError', 'Test camera missing');
        await checkCameraStartupFailure('NotReadableError', 'Test camera already in use');
        await evaluate('delete window.__plMedia.startupError');
        const retry = await startTrial();
        await click('Stop Examination');
        await verifyShutdown(retry.tracks.length, retry.peers.length);
        return;
    }
    const first = await startTrial();
    assert.equal(first.tracks.length, 1);
    assert.equal(first.peers.length, 1);
    console.log('Selected ICE path (candidate types and protocol only)', await icePath());
    if (!institutional && process.env.PL_BROWSER_TEST_REDUCED === '1') {
        const capture = await videoCounters();
        assert.ok(capture.width <= 480 && capture.height <= 360, 'reduced capture constraints');
        console.log(`PASS: reduced camera capture ${capture.width} × ${capture.height}`);
    }
    if (benchmarkMinutes) {
        const started = Date.now();
        const initial = await videoCounters();
        let last = initial;
        const rates = [];
        while (Date.now() - started < benchmarkMinutes * 60000 + 15000) {
            await sleep(4000);
            if ((await media()).peers.at(-1) !== 'connected') break;
            const current = await videoCounters();
            const seconds = (current.time - last.time) / 1000;
            if (seconds > 0) rates.push((current.frames - last.frames) / seconds);
            last = current;
        }
        assert.ok(rates.length, 'sampled frame rate');
        await verifyShutdown(1, 1);
        assert.ok(await evaluate("document.body.innerText.includes('Time limit reached')"));
        await cdp('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath: profile});
        await click('Download JSON report');
        const reports = () => fs.readdirSync(profile).filter(name => /^browser_trial_.*\.json$/.test(name));
        await until('one downloaded report', () => reports().length === 1, 10000);
        const report = JSON.parse(fs.readFileSync(path.join(profile, reports()[0]), 'utf8'));
        assert.ok(Object.hasOwn(report, 'source_revision'));
        assert.equal(report.frame_gap_basis, 'decoded_callback');
        assert.ok(Number.isFinite(report.processing_gap_count));
        assert.equal(report.planned_duration_s, benchmarkMinutes * 60);
        assert.equal(report.end_reason, 'Time limit reached');
        assert.equal(report.browser_camera_consent, true);
        assert.equal(report.automatic_evidence_consent, false);
        const seconds = (last.time - initial.time) / 1000;
        console.log('Generated-camera measurement', JSON.stringify({
            minutes: benchmarkMinutes, sampledSeconds: seconds,
            sentFps: (last.sentFrames - initial.sentFrames) / seconds,
            annotatedFps: (last.frames - initial.frames) / seconds, lowestSampleFps: Math.min(...rates),
            processedFps: report.average_webcam_fps, phoneLatencyMs: report.average_phone_latency_ms,
            firstAnnotatedMs: await evaluate('window.__plMedia.firstAnnotatedMs'),
            gaps: report.frame_gaps, gapSeconds: report.frame_gap_s,
        }));
        return;
    }
    if (process.env.PL_BROWSER_TEST_RECONNECT === '1') {
        await sleep(2500);
        const remaining = () => evaluate(String.raw`document.body.innerText.match(/Remaining\s+(\d{2}):(\d{2})/)?.slice(1)
            .reduce((seconds, part) => seconds * 60 + Number(part), 0)`);
        const before = await remaining();
        assert.ok(before > 0 && before < 60);
        await clickCameraControl('Stop camera');
        await until('old connection releases and retry is available', async () => {
            const state = await media();
            return state.peers[0] === 'closed' && state.tracks[0] === 'ended' &&
                await evaluate("document.body.innerText.includes('Select Start camera to retry')");
        }, 8000);
        await clickCameraControl('Start camera', 8000);
        await until('replacement peer connects', async () => {
            const state = await media();
            return state.peers.length === 2 && state.peers[0] === 'closed' && state.peers[1] === 'connected'
                && await enabled('Calibrate');
        }, 17000);
        assert.ok(await remaining() < before, 'recovery must keep the active exam clock');
        await click('Stop Examination');
        await verifyShutdown(2, 2);
        console.log('PASS: replacement peer resumes an existing trial and preserves its timer and report');
        return;
    }
    if (process.env.PL_BROWSER_TEST_DISCONNECT_ONLY === '1') {
        await clickCameraControl('Stop camera');
        await verifyShutdown(first.tracks.length, first.peers.length);
        assert.equal(await evaluate("document.body.innerText.includes('Browser camera disconnected')"), true);
        console.log('PASS: browser-initiated media termination');
        return;
    }
    await click('Calibrate');
    await until('calibration pauses countdown', () => evaluate("document.body.innerText.includes('Remaining (paused)')"));
    const duringCalibration = await annotatedFrames();
    await until('annotated video advances during calibration', async () => (await annotatedFrames()) > duringCalibration + 5, 8000);
    if (process.env.PL_BROWSER_TEST_PREVIEW_RECOVERY === '1') await checkPreviewRecovery();
    await until('calibration concludes and countdown resumes', () => evaluate("document.body.innerText.includes('Failed: too few valid samples') && !document.body.innerText.includes('Remaining (paused)')"), 20000);
    const afterCalibration = await annotatedFrames();
    await until('annotated video advances after calibration', async () => (await annotatedFrames()) > afterCalibration + 5, 8000);
    if (process.env.PL_BROWSER_TEST_FRAME_GAP === '1') await checkFrameGap();
    const continued = await media();
    assert.deepEqual(continued, first, 'calibration must preserve the browser camera track and peer');
    if (institutional) await sleep(12000);
    await click('Stop Examination');
    await verifyShutdown(first.tracks.length, first.peers.length);
    if (institutional) {
        await click('Return to my examinations');
        await until('assignment completed', () => evaluate("document.body.innerText.includes('No examinations are available to start')"));
        console.log('PASS: authenticated browser examination, calibration, durable completion and camera cleanup');
        return;
    }
    await click('New browser trial');
    const second = await startTrial();
    assert.equal(second.tracks.length, first.tracks.length + 1);
    assert.equal(second.peers.length, first.peers.length + 1);
    await until('automatic time limit', () => evaluate("document.body.innerText.includes('Time limit reached')"), 80000);
    await verifyShutdown(second.tracks.length, second.peers.length);
    console.log('PASS: manual stop, calibration pause/resume, repeated trial, automatic timeout');
}

run().catch(async error => {
    console.error(error.message);
    if (socket?.readyState === 1) {
        try { console.error(await evaluate('document.body.innerText.slice(0,1500)')); } catch {}
        try { console.error(await evaluate("Array.from(document.querySelectorAll('iframe')).map(f=>{try{return f.contentDocument.body.innerText.slice(0,500)}catch{return f.title}})")); } catch {}
        try { console.error(await media()); } catch {}
        try { console.error(await evaluate(`Array.from(document.querySelectorAll('iframe')).flatMap(frame => {
            const video = frame.contentDocument?.querySelector('video');
            return video ? [{width: video.videoWidth, height: video.videoHeight,
                playing: !video.paused, frames: video.getVideoPlaybackQuality().totalVideoFrames}] : [];
        })`)); } catch {}
        try {
            console.error(await evaluate(`(async () => {
                const frame = document.querySelector('iframe[title*=webrtc]');
                const v = frame?.contentDocument?.querySelector('video');
                const stats = await window.__plMedia.peers.at(-1)?.getStats();
                const inbound = stats && [...stats.values()].find(r => r.type === 'inbound-rtp' && r.kind === 'video');
                return {view: v && {paused: v.paused, muted: v.muted, ready: v.readyState,
                                    width: v.videoWidth, height: v.videoHeight, time: v.currentTime,
                                    videoFrames: v.getVideoPlaybackQuality().totalVideoFrames,
                                    iframeHeight: frame.clientHeight, liveStream: !!v.srcObject},
                        inbound: inbound && {bytes: inbound.bytesReceived, frames: inbound.framesReceived,
                                             decoded: inbound.framesDecoded, width: inbound.frameWidth,
                                             height: inbound.frameHeight, keys: inbound.keyFramesDecoded}};
            })()`));
        } catch {}
    }
    process.exitCode = 1;
}).finally(async () => {
    if (socket?.readyState === 1) {
        socket.send(JSON.stringify({ id: ++serial, method: 'Browser.close' }));
        socket.close();
    }
    chrome.kill();
    await sleep(1000);
    if (path.dirname(path.resolve(profile)) === path.resolve(os.tmpdir()) &&
        path.basename(profile).startsWith('proctorlens-fake-camera-')) {
        try { fs.rmSync(profile, { recursive: true, force: true }); } catch {}
    }
});
