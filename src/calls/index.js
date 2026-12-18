// Public surface of the call system.
// Importing this module (App.jsx does, at the top) also defines the native
// background notification task, which must exist when the JS bundle starts.
export { callApi } from './callApi';
export {
    dismissCallNotifications, ensurePermission, openNotificationSettings, registerForPush,
    setupNotificationInfrastructure, showBrowserMessageNotification, unregisterForPush,
} from './callNotifications';
export {
    getActiveChatPartner, isInCall, isSocketConnected, setActiveChatPartner, setInCall, setSocketConnected,
} from './callState';
export { describeRole } from './payload';
export { useCallController } from './useCallController';
