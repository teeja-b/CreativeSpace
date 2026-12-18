// Small bits of app-wide state that non-React code (notification handler,
// background task) needs to read.

let inCall = false;
export const setInCall = (v) => { inCall = !!v; };
export const isInCall = () => inCall;

// Which chat is open, so a message from that person doesn't pop a banner.
let activeChatPartnerId = null;
export const setActiveChatPartner = (id) => { activeChatPartnerId = id == null ? null : String(id); };
export const getActiveChatPartner = () => activeChatPartnerId;

// Whether the app's socket is connected (in-app banners cover messages then).
let socketConnected = false;
export const setSocketConnected = (v) => { socketConnected = !!v; };
export const isSocketConnected = () => socketConnected;
