import api from './api'

/**
 * Authentication Service
 * Manages identity, JWT tokens, TOTP 2FA, and user session requests to the FastAPI backend
 */
export const authService = {
  /**
   * Log in user (Step 1)
   * Returns either full Token payload or { requires_2fa: true, temp_token, expires_in }
   */
  async login(email, password) {
    const response = await api.post('/auth/login', {
      email,
      password,
    })
    return response.data
  },

  /**
   * Verify TOTP 6-digit code during login (Step 2 - no JWT required)
   */
  async verify2FA(tempToken, code) {
    const response = await api.post('/auth/2fa/verify', {
      temp_token: tempToken,
      code,
    })
    return response.data
  },

  /**
   * Generate TOTP secret & base64 QR code (JWT required)
   */
  async setup2FA() {
    const response = await api.post('/auth/2fa/setup')
    return response.data
  },

  /**
   * Confirm first 6-digit TOTP code to enable 2FA (JWT required)
   */
  async enable2FA(code) {
    const response = await api.post('/auth/2fa/enable', {
      code,
    })
    return response.data
  },

  /**
   * Disable 2FA for non-admin users (JWT required)
   */
  async disable2FA(password, code = '') {
    const payload = { password }
    if (code && code.trim()) {
      payload.code = code.trim()
    }
    const response = await api.post('/auth/2fa/disable', payload)
    return response.data
  },

  /**
   * Reset forgotten password autonomously using TOTP 2FA code (no SMTP required)
   */
  async resetPasswordWithTotp({ email, code, newPassword, confirmPassword }) {
    const response = await api.post('/auth/password-reset/totp', {
      email,
      code,
      new_password: newPassword,
      confirm_password: confirmPassword,
    })
    return response.data
  },

  /**
   * Register new user
   */
  async register(userData) {
    const response = await api.post('/auth/register', userData)
    return response.data
  },

  /**
   * Fetch current authenticated user profile
   */
  async getProfile() {
    const response = await api.get('/auth/me')
    return response.data
  },

  /**
   * Clear local session token
   */
  logout() {
    localStorage.removeItem('token')
  },
}

export default authService
