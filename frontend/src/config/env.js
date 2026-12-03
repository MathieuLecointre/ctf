/**
 * Runtime environment flags
 * Strict production mode by default (VITE_DEMO_MODE must be explicitly 'true' to enable mocks)
 */
export const IS_DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'true'
