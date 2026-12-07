// Define valid event types
export const VALID_EVENT_TYPES = [
  'CREATE_ACCOUNT',
  'UPDATE_ACCOUNT',
  'CREATE_ASSET',
  'UPDATE_ASSET',
  'TRANSFER_ASSET',
  'CREATE_CONTRACT',
  'UPDATE_CONTRACT',
  'EXECUTE_CONTRACT',
  'CREATE_EVENT',
  'UPDATE_EVENT',
  'CREATE_TRIGGER',
  'UPDATE_TRIGGER',
];

// Method: createApp()
function createApp() {
  // ...
  // Set up event types for webhook registration
  const validEventTypes = VALID_EVENT_TYPES;
  // ...
}
