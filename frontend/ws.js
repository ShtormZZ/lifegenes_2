// Live connection to the server (WebSocket /ws): the status, statistics, this tab's own
// view and its pictures are pushed here; view changes go back. Protocol: backend hub.py.
// Reconnects by itself, with a growing pause while the server is away.

import { clientId, renewClientId } from './api.js';

const RETRY_MIN_MS = 500;
const RETRY_MAX_MS = 5000;

// handlers: hello() -> the fields of the first message ({restore, show}); onOpen(); onClose();
// onMessage(json); onPicture(header, blob or, for zoom v2 cells, bytes); onBytes(kind, n):
// each message's size as received (unpacked), kind 'world', 'zoom', 'stats' or 'other'.
// Returns { send(msg) }.
export function connectLive({ hello, onOpen, onClose, onMessage, onPicture, onBytes }) {
  let socket = null;
  let retry = RETRY_MIN_MS;
  const decoder = new TextDecoder();

  const send = (msg) => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(msg));
  };

  const open = () => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    socket = new WebSocket(`${proto}://${location.host}/ws?client=${encodeURIComponent(clientId())}`);
    socket.binaryType = 'arraybuffer';
    socket.onopen = () => {
      retry = RETRY_MIN_MS;
      send({ type: 'hello', ...hello() });
      onOpen();
    };
    socket.onmessage = (e) => {
      if (typeof e.data === 'string') {
        const msg = JSON.parse(e.data);
        onBytes?.(msg.type === 'stats' ? 'stats' : 'other', e.data.length); // ASCII: chars = bytes
        if (msg.type === 'new_id') {
          // another tab uses our id (a duplicated tab copies sessionStorage)
          renewClientId();
          retry = 0;
          return;
        }
        onMessage(msg);
        return;
      }
      // uint32 LE header length, JSON header, image bytes
      const n = new DataView(e.data).getUint32(0, true);
      const header = JSON.parse(decoder.decode(new Uint8Array(e.data, 4, n)));
      onBytes?.(header.kind, e.data.byteLength);
      const body = new Uint8Array(e.data, 4 + n);
      // zoom v2 sends cell records, the rest are pictures
      onPicture(header, header.fmt === 'cells' ? body : new Blob([body], { type: `image/${header.fmt}` }));
    };
    socket.onclose = () => {
      onClose();
      if (leaving) return;
      setTimeout(open, retry);
      retry = Math.min(Math.max(retry * 2, RETRY_MIN_MS), RETRY_MAX_MS);
    };
  };

  // A page that is left closes its connection at once, also when the browser keeps it to
  // come back to (back-forward cache): left open, it kept its SYNC and its id going.
  let leaving = false;
  window.addEventListener('pagehide', () => {
    leaving = true;
    socket?.close();
  });
  window.addEventListener('pageshow', (e) => {
    if (!e.persisted) return;
    leaving = false;
    if (socket?.readyState === WebSocket.CLOSED) open();
  });

  open();
  return { send };
}
