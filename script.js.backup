let micO=false, headO=false, toggleOpen=false;
let socket=null, username=localStorage.getItem('dc_username')||'Anonymou5', avatar=localStorage.getItem('dc_avatar')||'./Assets/img-icon-profile.jpeg';
let activeDM=null, typingTimer=null, peer=null, localStream=null, callTarget=null;
const x=new Audio('./Assets/discordmute_IZNcLx2.mp3'), y=new Audio('./Assets/discord-unmute-sound.mp3');

window.addEventListener('load',()=>{
  setTimeout(()=>document.getElementById('loader')?.remove(), 1200);
  applyProfile(); setupOriginalUI(); connect();
});
function esc(s){const d=document.createElement('div');d.textContent=s??'';return d.innerHTML}
function applyProfile(){document.querySelector('.profile .txt p').textContent=username;document.querySelector('.profile .left img').src=avatar;document.querySelector('.profile .txt span').textContent='Online'}
function setupOriginalUI(){
 document.querySelectorAll('.f-li').forEach(el=>el.addEventListener('click',e=>{if(e.target.closest('.fa-xmark'))return;openChat(el.querySelector('p')?.textContent.trim()||'Friend',el.querySelector('img')?.src||'')}));
 document.querySelector('.fa-gear')?.addEventListener('click',openSettings);
 document.querySelector('.dm h1 .fa-plus')?.addEventListener('click',()=>openSettings());
 document.querySelector('.icons-end .fa-comment')?.addEventListener('click',()=>openChat('New message',''));
 document.querySelector('.icons-end .fa-circle-question')?.addEventListener('click',()=>alert('Discord UI Clone\nText chat, presence, reactions, settings and voice calling are enabled.'));
}
function connect(){
 const tag=document.createElement('script'); tag.src='https://cdn.socket.io/4.8.1/socket.io.min.js'; tag.onload=()=>{
  socket=io(); socket.on('connect',()=>{socket.emit('identify',{username,avatar}); if(activeDM) loadChat(activeDM.name)});
  socket.on('presence',p=>document.querySelector('.icons-end')?.setAttribute('data-online',`${p.users?.length||0} online`));
  socket.on('channel_history',d=>renderMessages(d.messages||[]));
  socket.on('message',m=>{if(activeDM&&m.channel===dmChannel(activeDM.name)) appendMessage(m)});
  socket.on('typing',d=>showTyping(d));
  socket.on('reaction_update',d=>updateReaction(d));
  socket.on('incoming_call',incomingCall); socket.on('call_signal',handleSignal); socket.on('call_accepted',async d=>{if(peer){await peer.setRemoteDescription(d.answer);showCall('Connected to '+d.target,true);}}); socket.on('call_ended',endCallUI);
 }; document.head.appendChild(tag);
}
function dmChannel(name){return 'dm_'+name.toLowerCase().replace(/[^a-z0-9]+/g,'_').slice(0,40)}
function openChat(name,img){activeDM={name,img}; const r=document.getElementById('r'); r.style.display='flex'; r.innerHTML=`<div class="dc-chat"><div class="dc-chat-head"><button class="dc-back" onclick="closeChat()">←</button><img src="${esc(img||'./Assets/img-icon.png')}"><div><b>${esc(name)}</b><small>Direct Message</small></div><div class="dc-head-actions"><button onclick="startCall('${esc(name)}')" title="Call">☎</button><button onclick="openSettings()" title="Settings">⚙</button></div></div><div class="dc-messages" id="dc-messages"><div class="dc-empty">Loading messages…</div></div><div class="dc-typing" id="dc-typing"></div><div class="dc-compose"><textarea id="dc-input" rows="1" placeholder="Message @${esc(name)}"></textarea><button id="dc-send">➤</button></div></div>`;
 document.getElementById('dc-send').onclick=sendCurrent; const input=document.getElementById('dc-input'); input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();sendCurrent()} }); input.addEventListener('input',()=>{socket?.emit('typing',{channel:dmChannel(name),username,typing:true});clearTimeout(typingTimer);typingTimer=setTimeout(()=>socket?.emit('typing',{channel:dmChannel(name),username,typing:false}),900)});
 if(socket) loadChat(name); if(window.innerWidth<750){document.getElementById('s').style.display='none';toggleOpen=true}
}
function closeChat(){activeDM=null; location.reload()}
function loadChat(name){socket.emit('load_channel',{channel:dmChannel(name)})}
function sendCurrent(){const i=document.getElementById('dc-input');const content=i.value.trim();if(!content||!socket||!activeDM)return;socket.emit('send_message',{channel:dmChannel(activeDM.name),username,avatar,content});i.value='';i.focus()}
function renderMessages(msgs){const box=document.getElementById('dc-messages');if(!box)return;box.innerHTML=msgs.length?'':'<div class="dc-empty">No messages yet. Say hello!</div>';msgs.forEach(appendMessage);scrollBottom()}
function appendMessage(m){const box=document.getElementById('dc-messages');if(!box)return;if(box.querySelector('.dc-empty'))box.innerHTML='';if(box.querySelector(`[data-mid="${m.id}"]`))return;const row=document.createElement('div');row.className='dc-msg';row.dataset.mid=m.id;const dt=new Date(m.created_at*1000);row.innerHTML=`<img src="${esc(m.avatar||'./Assets/img-icon.png')}"><div class="dc-msg-body"><div><b>${esc(m.username)}</b><time>${dt.toLocaleString([], {hour:'numeric',minute:'2-digit'})}</time></div><p>${esc(m.content).replace(/\n/g,'<br>')}</p><div class="dc-reactions"><button onclick="react(${m.id},'❤️')">❤️</button><button onclick="react(${m.id},'👍')">👍</button><button onclick="react(${m.id},'😂')">😂</button><button onclick="react(${m.id},'🔥')">🔥</button></div></div>`;box.appendChild(row);scrollBottom()}
function react(id,e){socket?.emit('reaction',{message_id:id,emoji:e,username})}
function updateReaction(d){const row=document.querySelector(`[data-mid="${d.message_id}"] .dc-reactions`);if(!row)return;let extra=row.querySelector('.dc-counts');if(!extra){extra=document.createElement('span');extra.className='dc-counts';row.appendChild(extra)}extra.textContent=d.reactions.map(r=>`${r.emoji} ${r.n}`).join('  ')}
function scrollBottom(){const b=document.getElementById('dc-messages');if(b)setTimeout(()=>b.scrollTop=b.scrollHeight,20)}
function showTyping(d){const t=document.getElementById('dc-typing');if(t)t.textContent=d.typing?`${d.username} is typing…`:''}
function openSettings(){const old=document.getElementById('dc-settings');old?.remove();const m=document.createElement('div');m.id='dc-settings';m.innerHTML=`<div class="dc-modal"><button class="dc-close" onclick="this.closest('#dc-settings').remove()">×</button><h2>User Settings</h2><label>Username<input id="dc-name" maxlength="32" value="${esc(username)}"></label><label>Avatar URL<input id="dc-avatar" value="${esc(avatar)}"></label><div class="dc-setting-preview"><img src="${esc(avatar)}"><span>Changes are saved on this device.</span></div><button class="dc-save" onclick="saveSettings()">Save Changes</button></div>`;document.body.appendChild(m)}
function saveSettings(){username=(document.getElementById('dc-name').value.trim()||'Anonymous').slice(0,32);avatar=document.getElementById('dc-avatar').value.trim()||'./Assets/img-icon-profile.jpeg';localStorage.setItem('dc_username',username);localStorage.setItem('dc_avatar',avatar);applyProfile();socket?.emit('identify',{username,avatar});document.getElementById('dc-settings').remove()}
function mic(){micO=!micO;document.getElementById('mic').className=micO?'fa-solid fa-microphone-slash mute':'fa-solid fa-microphone';(micO?x:y).play().catch(()=>{}) ; if(localStream)localStream.getAudioTracks().forEach(t=>t.enabled=!micO)}
function headp(){headO=!headO;document.getElementById('head').className=headO?'fa-solid fa-headphones mute':'fa-solid fa-headphones';(headO?x:y).play().catch(()=>{});if(peer)peer.getReceivers().forEach(r=>{if(r.track)r.track.enabled=!headO})}
function openToggle(){if(innerWidth<750){const s=document.getElementById('s'),r=document.getElementById('r');if(!toggleOpen){s.style.display='none';r.style.display='flex';toggleOpen=true}else{s.style.display='block';r.style.display='none';toggleOpen=false}}}

async function makePeer(target){peer=new RTCPeerConnection({iceServers:[{urls:'stun:stun.l.google.com:19302'}]});localStream=await navigator.mediaDevices.getUserMedia({audio:true,video:false});localStream.getTracks().forEach(t=>peer.addTrack(t,localStream));peer.onicecandidate=e=>{if(e.candidate)socket.emit('call_signal',{target,candidate:e.candidate,from:username})};peer.ontrack=e=>{let a=document.getElementById('dc-remote-audio');if(!a){a=document.createElement('audio');a.id='dc-remote-audio';a.autoplay=true;document.body.appendChild(a)}a.srcObject=e.streams[0]};peer.onconnectionstatechange=()=>{if(['failed','disconnected','closed'].includes(peer.connectionState))endCallUI()};return peer}
async function startCall(name){if(!socket)return;const target=prompt('Enter the other user\'s exact username to call:',name)||name;callTarget=target;try{await makePeer(target);const offer=await peer.createOffer();await peer.setLocalDescription(offer);socket.emit('call_user',{target,from:username,offer});showCall('Calling '+target+'…',false)}catch(e){alert('Microphone access is required for voice calls. '+e.message)}}
function incomingCall(d){if(!confirm(`${d.from} is calling you. Answer?`)){socket.emit('call_end',{target:d.from,from:username});return}callTarget=d.from;makePeer(d.from).then(async()=>{await peer.setRemoteDescription(d.offer);const answer=await peer.createAnswer();await peer.setLocalDescription(answer);socket.emit('call_accept',{target:d.from,from:username,answer});showCall('Connected to '+d.from,true)}).catch(e=>alert('Could not access microphone: '+e.message))}
async function handleSignal(d){if(!peer||d.from===username)return;if(d.candidate)await peer.addIceCandidate(d.candidate).catch(()=>{});}
function showCall(text,connected){let m=document.getElementById('dc-call');if(!m){m=document.createElement('div');m.id='dc-call';document.body.appendChild(m)}m.innerHTML=`<div><strong>☎ Voice Call</strong><span>${esc(text)}</span><button onclick="endCall()">End Call</button></div>`}
function endCall(){if(callTarget)socket?.emit('call_end',{target:callTarget,from:username});endCallUI()}
function endCallUI(){localStream?.getTracks().forEach(t=>t.stop());localStream=null;peer?.close();peer=null;callTarget=null;document.getElementById('dc-call')?.remove();document.getElementById('dc-remote-audio')?.remove()}
