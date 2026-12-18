const wall = document.querySelector("#wall");
const relay = wall.dataset.relay + "/api/";
const controls = document.querySelector("nav");
const retry = document.querySelector("#retry");
const notice = document.querySelector("#notice");
let selected = -1;
const feeds = Array.from(wall.querySelectorAll(".feed"), (tile, index) => {
  const name = tile.querySelector(".name").textContent;
  const id = encodeURIComponent(tile.dataset.stream);
  tile.onclick = () => {
    if (Date.now() < ignoreClick) return;
    if (zoom > 1) setZoom(1);
    else show(selected === -1 ? index : -1);
  };
  const canvas = tile.querySelector("canvas");
  const sample = document.createElement("canvas");
  sample.width = 24;
  sample.height = 16;
  return { id, name, tile, canvas, context:canvas.getContext("2d",{alpha:false}),
    probe:sample.getContext("2d",{willReadFrequently:true}), video:tile.querySelector("video"), image:tile.querySelector("img"),
    label:tile.querySelector(".state"), last:0, picture:0, nextPhoto:0, nextVideo:0, mode:"rtc" };
});

// Keep the four-camera view on one screen. Larger sets can scroll on a phone.
const columns = Math.min(4, Math.ceil(Math.sqrt(feeds.length)));
wall.style.setProperty("--columns", columns);
if (feeds.length === 1) {
  document.querySelector("#prev").hidden = document.querySelector("#next").hidden = true;
}

function state(f, kind, text) {
  if (f.tile.dataset.state !== kind) f.tile.dataset.state = kind;
  if (f.label.textContent !== text) f.label.textContent = text;
}
function dropPicture(f) {
  f.image.hidden = true;
  f.image.removeAttribute("src");
  if (f.url) URL.revokeObjectURL(f.url);
  f.url = null;
  f.picture = 0;
}
// One outstanding request per camera. Never save frames or use stale images as video.
async function picture(f) {
  const task = new AbortController();
  f.still = task;
  const timer = setTimeout(() => task.abort(), 6500);
  try {
    const width = selected === -1 ? 640 : 1280;
    const response = await fetch(relay+"frame.jpeg?src="+f.id+"&width="+width, {
      cache:"no-store", credentials:"omit", signal:task.signal
    });
    if (!response.ok || !response.headers.get("content-type")?.startsWith("image/jpeg")) return;
    const blob = await response.blob();
    if (task.signal.aborted || f.still !== task || f.tile.dataset.state === "live") return;
    const url = URL.createObjectURL(blob);
    const probe = new Image();
    probe.src = url;
    try { await probe.decode(); }
    catch { URL.revokeObjectURL(url); return; }
    if (task.signal.aborted || f.still !== task || f.tile.dataset.state === "live") {
      URL.revokeObjectURL(url);
      return;
    }
    if (f.url) URL.revokeObjectURL(f.url);
    f.image.src = f.url = url;
    f.image.hidden = false;
    f.picture = Date.now();
    state(f, "preview", "Snapshot · now");
  } catch { /* Retry on the next scheduled refresh. */ }
  finally {
    clearTimeout(timer);
    if (f.still === task) {
      f.still = null;
      f.nextPhoto = Date.now() + (selected < 0 ? 2000 : 1000);
    }
  }
}
function stopVideo(f) {
  const session = f.session;
  f.session = null;
  session?.abort.abort();
  session?.pc?.close();
  if (f.callback !== undefined) f.video.cancelVideoFrameCallback(f.callback);
  f.callback = undefined;
  f.video.ontimeupdate = null;
  f.canvas.width = f.canvas.height = 1;
  f.video.srcObject = null;
  if (f.video.hasAttribute("src")) {
    f.video.removeAttribute("src");
    f.video.load();
  }
  f.last = 0;
}
function stop(f) {
  stopVideo(f);
  f.still?.abort();
  f.still = null;
  dropPicture(f);
  f.nextVideo = f.nextPhoto = 0;
  state(f,"pending","Connecting…");
}
async function startVideo(f) {
  const v = f.video;
  const session = {abort:new AbortController(), since:Date.now(), paint:0};
  f.session = session;
  const frame = () => {
    if (session !== f.session || v.paused || v.readyState < 2 || !v.videoWidth) return;
    // Render to a normal canvas so playback does not depend on Safari compositing
    // multiple hardware video layers. Only mark Live after checking the painted surface.
    const now = Date.now();
    if (now - session.paint < (selected < 0 ? 65 : 30)) return;
    session.paint = now;
    const width = Math.min(v.videoWidth, selected < 0 ? 960 : 1920);
    const height = Math.round(width * v.videoHeight / v.videoWidth);
    if (f.canvas.width !== width || f.canvas.height !== height) {
      f.canvas.width = width;
      f.canvas.height = height;
    }
    try {
      f.context.drawImage(v,0,0,width,height);
      if (!f.last || now - f.last > 650) {
        f.probe.drawImage(f.canvas,0,0,24,16);
        const pixels = f.probe.getImageData(0,0,24,16).data;
        let min = 765, max = 0;
        for (let i=0; i<pixels.length; i+=4) {
          const sum = pixels[i]+pixels[i+1]+pixels[i+2];
          min = Math.min(min,sum);
          max = Math.max(max,sum);
        }
        if (max - min < 12) return;
        f.last = now;
      }
    } catch {
      session.failed = true;
      return;
    }
    if (f.tile.dataset.state !== "live") {
      f.still?.abort();
      dropPicture(f);
      state(f,"live","Live");
    }
  };
  if (v.requestVideoFrameCallback) {
    const watch = () => {
      if (session !== f.session) return;
      frame();
      f.callback = v.requestVideoFrameCallback(watch);
    };
    watch();
  } else v.ontimeupdate = frame;
  v.muted = true;
  try {
    if (f.mode === "hls" || !window.RTCPeerConnection) {
      v.crossOrigin = "anonymous";
      v.src = relay+"stream.m3u8?src="+f.id+"&mp4";
      await v.play();
      return;
    }
    const pc = session.pc = new RTCPeerConnection({iceServers:[]});
    pc.addTransceiver("video",{direction:"recvonly"});
    pc.ontrack = ({track}) => {
      if (f.session !== session) return;
      v.srcObject = new MediaStream([track]);
      v.play().catch(() => {});
    };
    await pc.setLocalDescription(await pc.createOffer());
    if (session !== f.session) return;
    const response = await fetch(relay+"webrtc?src="+f.id, {
      method:"POST", headers:{"Content-Type":"application/sdp"},
      credentials:"omit", body:pc.localDescription.sdp, signal:session.abort.signal
    });
    if (!response.ok) throw new Error("Relay unavailable");
    await pc.setRemoteDescription({type:"answer",sdp:await response.text()});
  } catch {
    if (session === f.session) session.failed = true;
  }
}
function update() {
  if (document.hidden) return;
  const now = Date.now();
  const visible = feeds.filter(f => !f.tile.hidden);
  for (const f of visible) {
    if (f.last && now - f.last < 3500) continue;
    if (!f.started) {
      f.started = now;
      f.nextPhoto = now + 1100;
    }
    if (f.session && (f.session.failed || f.last || now - f.session.since > 9500)) {
      stopVideo(f);
      const native = f.video.canPlayType("application/vnd.apple.mpegurl") === "probably";
      f.mode = native && f.mode === "rtc" ? "hls" : "rtc";
      f.nextVideo = now + (f.mode === "hls" ? 0 : 10000);
    }
    if (!f.session && now >= f.nextVideo) startVideo(f);
    if (!f.still && now >= f.nextPhoto) picture(f);
    if (f.picture && now - f.picture < 12000) {
      const age = Math.floor((now - f.picture)/1000);
      state(f,"preview",age ? "Snapshot · "+age+"s ago" : "Snapshot · now");
    } else if (now - f.started > 7000) {
      if (f.picture) dropPicture(f);
      state(f,"offline","Offline · retrying");
    } else state(f,"pending","Connecting…");
  }
  notice.hidden = !visible.every(f => f.tile.dataset.state === "offline");
}
function restart() {
  for (const f of feeds) {
    stop(f);
    f.mode = "rtc";
    f.started = 0;
  }
  update();
}
const scaleBar = document.querySelector("#scale");
let zoom = 1, x = 0, y = 0, drag = null, ignoreClick = 0;
function setZoom(value) {
  zoom = value;
  drag = null;
  wall.classList.toggle("magnified",zoom > 1);
  wall.style.setProperty("--scale",zoom);
  wall.style.setProperty("--x","0px");
  wall.style.setProperty("--y","0px");
  Array.from(scaleBar.querySelectorAll("button")).forEach((button,i) => button.setAttribute("aria-pressed",i + 1 === zoom));
  x = y = 0;
  if (selected >= 0) {
    const f = feeds[selected];
    f.tile.setAttribute("aria-label",f.name + (zoom > 1 ? " · Reset zoom" : " · Show all cameras"));
  }
}
Array.from(scaleBar.querySelectorAll("button")).forEach((button,i) => button.onclick = () => setZoom(i + 1));
wall.addEventListener("pointerdown",e => {
  if (!e.isPrimary || zoom === 1 || selected < 0) return;
  const f = feeds[selected];
  f.tile.setPointerCapture(e.pointerId);
  drag = {startX:e.clientX, startY:e.clientY, x, y};
});
wall.addEventListener("pointermove", e => {
  if (!drag || !e.isPrimary || selected < 0) return;
  const f = feeds[selected];
  const w = f.tile.clientWidth, h = f.tile.clientHeight - 40;
  const ratio = f.video.videoWidth / f.video.videoHeight || f.image.naturalWidth / f.image.naturalHeight || 16/9;
  const limitX = Math.max(0,(Math.min(w,h*ratio)*zoom - w)/2);
  const limitY = Math.max(0,(Math.min(h,w/ratio)*zoom - h)/2);
  const dx = e.clientX - drag.startX, dy = e.clientY - drag.startY;
  if (Math.hypot(dx,dy) > 5) ignoreClick = Date.now()+500;
  x = Math.max(-limitX,Math.min(limitX,drag.x+dx));
  y = Math.max(-limitY,Math.min(limitY,drag.y+dy));
  wall.style.setProperty("--x",x+"px");
  wall.style.setProperty("--y",y+"px");
});
for (const event of ["pointerup","pointercancel"]) wall.addEventListener(event,()=>{drag=null;});
window.addEventListener("resize", () => setZoom(zoom));
function show(index, focus = true) {
  const before = selected;
  selected = index;
  const single = index >= 0;
  wall.classList.toggle("single",single);
  scaleBar.hidden = controls.hidden = !single;
  if (single) document.querySelector("#direct").href = new URL("../stream.html?src="+feeds[index].id,relay).href;
  setZoom(1);
  for (const [i,f] of feeds.entries()) {
    const hide = single && i !== index;
    if (hide && !f.tile.hidden) stop(f);
    if (!hide && f.tile.hidden) f.started = 0;
    f.tile.hidden = hide;
    f.tile.setAttribute("aria-label", single ? f.name+" · Show all cameras" : "Enlarge "+f.name);
    f.tile.querySelector("path").setAttribute("d",single
      ? "M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6"
      : "M9 3H3v6m18 0V3h-6M3 15v6h6m6 0h6v-6");
  }
  update();
  const current = feeds[single ? index : before];
  if (focus) current?.tile.focus({preventScroll:single});
  if (current?.video.paused && current.video.srcObject) current.video.play().catch(()=>{});
}
function step(offset) {
  if (feeds.length === 1) return;
  show((selected + offset + feeds.length) % feeds.length);
}
document.querySelector("#prev").onclick = () => step(-1);
document.querySelector("#next").onclick = () => step(1);
document.querySelector("#all").onclick = () => show(-1);
retry.onclick = () => {
  retry.classList.add("busy");
  setTimeout(() => retry.classList.remove("busy"),750);
  restart();
};
document.addEventListener("keydown", e => {
  if (selected < 0) return;
  if (e.key === "Escape") show(-1);
  if (e.key === "ArrowLeft") step(-1);
  if (e.key === "ArrowRight") step(1);
});
let touch;
wall.addEventListener("touchstart", e => {
  touch = zoom === 1 && e.touches.length === 1 && selected >= 0 ? e.touches[0] : null;
},{passive:true});
wall.addEventListener("touchend", e => {
  if (!touch || e.touches.length || selected < 0) return;
  const dx = e.changedTouches[0].clientX - touch.clientX;
  const dy = e.changedTouches[0].clientY - touch.clientY;
  touch = null;
  if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy)*1.5) {
    if (e.cancelable) e.preventDefault();
    ignoreClick = Date.now()+350;
    step(dx < 0 ? 1 : -1);
  }
},{passive:false});
window.addEventListener("online", restart);
window.addEventListener("pagehide", () => feeds.forEach(stop));
window.addEventListener("pageshow", update);
document.addEventListener("visibilitychange", restart);
show(-1,false);
setInterval(update,750);
