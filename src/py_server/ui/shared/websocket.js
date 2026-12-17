/** 看板 WebSocket 客户端：自动重连与心跳。 */
export function createDashboardSocket({ onMessage, onState }) {
  let socket = null;
  let retry = 0;
  let reconnectTimer = null;
  let pingTimer = null;
  let closed = false;

  const url = `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws/dashboard`;

  function setState(state) {
    onState?.(state);
  }

  function startPing() {
    clearInterval(pingTimer);
    pingTimer = setInterval(() => {
      if (socket?.readyState === WebSocket.OPEN) socket.send("ping");
    }, 20000);
  }

  function scheduleReconnect() {
    if (closed) return;
    setState("reconnecting");
    const delay = Math.min(10000, 1000 * 2 ** retry);
    retry += 1;
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connect, delay);
  }

  function connect() {
    if (closed) return;
    setState("connecting");
    try {
      socket = new WebSocket(url);
    } catch {
      scheduleReconnect();
      return;
    }
    socket.addEventListener("open", () => {
      retry = 0;
      setState("connected");
      startPing();
    });
    socket.addEventListener("message", (event) => {
      let payload;
      try {
        payload = JSON.parse(event.data);
      } catch {
        return;
      }
      if (payload?.type === "pong") return;
      onMessage?.(payload);
    });
    socket.addEventListener("close", () => {
      clearInterval(pingTimer);
      if (!closed) scheduleReconnect();
    });
    socket.addEventListener("error", () => {
      try { socket?.close(); } catch { /* ignore */ }
    });
  }

  function close() {
    closed = true;
    clearTimeout(reconnectTimer);
    clearInterval(pingTimer);
    try { socket?.close(); } catch { /* ignore */ }
    setState("disconnected");
  }

  return { connect, close };
}
