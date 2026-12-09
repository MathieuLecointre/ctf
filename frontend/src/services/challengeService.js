import api from './api'
import { mockChallenges } from '../data/mockChallenges'
import { IS_DEMO_MODE } from '../config/env'

/**
 * UI metadata for PostgreSQL v1.4 instance statuses
 */
export const INSTANCE_STATUS_META = {
  creation: {
    label: 'Démarrage…',
    badgeClass: 'text-amber-400 bg-amber-500/10 border-amber-500/40',
    dotClass: 'bg-amber-400 animate-ping'
  },
  en_ligne: {
    label: 'En ligne',
    badgeClass: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/40',
    dotClass: 'bg-emerald-400 animate-pulse'
  },
  arretee: {
    label: 'Arrêtée',
    badgeClass: 'text-slate-400 bg-slate-500/10 border-slate-500/40',
    dotClass: 'bg-slate-400'
  },
  expiree: {
    label: 'Expirée',
    badgeClass: 'text-slate-400 bg-slate-500/10 border-slate-500/40',
    dotClass: 'bg-slate-400'
  },
  erreur: {
    label: 'Erreur',
    badgeClass: 'text-[#ff3e3e] bg-[#ff3e3e]/10 border-[#ff3e3e]/40',
    dotClass: 'bg-[#ff3e3e]'
  }
}

/**
 * Map PostgreSQL v1.4 statuses (creation, en_ligne, arretee, expiree, erreur)
 * while staying compatible with English mock statuses
 */
export function normalizeInstanceStatus(rawStatus) {
  if (!rawStatus) return 'arretee'
  const s = String(rawStatus).toLowerCase()
  if (['creation', 'loading', 'starting', 'pending'].includes(s)) return 'creation'
  if (['en_ligne', 'running', 'online', 'active'].includes(s)) return 'en_ligne'
  if (['arretee', 'stopped', 'idle'].includes(s)) return 'arretee'
  if (['expiree', 'expired'].includes(s)) return 'expiree'
  if (['erreur', 'error', 'failed'].includes(s)) return 'erreur'
  return 'arretee'
}

/**
 * Compute remaining seconds from date_expiration / expires_at or expires_in
 */
export function computeRemainingSeconds(data, fallbackSeconds = 3600) {
  if (!data) return fallbackSeconds
  const rawExpiry = data.date_expiration || data.expires_at
  if (rawExpiry) {
    const expiryMs = new Date(rawExpiry).getTime()
    if (!Number.isNaN(expiryMs)) {
      return Math.max(0, Math.floor((expiryMs - Date.now()) / 1000))
    }
  }
  if (typeof data.expires_in === 'number') return Math.max(0, data.expires_in)
  if (typeof data.expiresIn === 'number') return Math.max(0, data.expiresIn)
  return fallbackSeconds
}

/**
 * Normalize challenge payload from backend API or mock data
 */
function normalizeChallenge(chal) {
  if (!chal) return chal
  const rawAuthor = chal.author || chal.auteur || ''
  const rawSolvedPercent =
    chal.solvedPercent ?? chal.taux_reussite ?? chal.solve_rate ?? chal.completion_rate ?? null
  return {
    ...chal,
    author: typeof rawAuthor === 'string' ? rawAuthor.trim() : '',
    solvedPercent: typeof rawSolvedPercent === 'number' ? rawSolvedPercent : null,
    borderAccent: chal.borderAccent || 'border-[#333f59]',
    type_acces: chal.type_acces || chal.accessType || 'web',
    fichier_url: chal.fichier_url ?? chal.fileUrl ?? null,
    isActive: chal.isActive ?? chal.is_active ?? true,
    timeoutMinutes: chal.timeoutMinutes ?? chal.timeout_minutes ?? 60
  }
}

/**
 * Challenge Service - V1 Web HTTPS Specifications & Admin Back-office
 * Handles challenge discovery, Docker instance lifecycle (start, stop, extend),
 * flag validation, and Admin CRUD operations with resilient offline fallback.
 */
export const challengeService = {
  /**
   * Fetch all CTF challenges from backend (with offline fallback)
   * @returns {Promise<Array>} List of normalized challenges
   */
  async getChallenges() {
    try {
      const response = await api.get('/challenges')
      return Array.isArray(response.data) ? response.data.map(normalizeChallenge) : []
    } catch (err) {
      if (!IS_DEMO_MODE) {
        throw err
      }
      console.warn('[Challenge Service / Demo Fallback] Backend indisponible. Chargement des défis mockés.')
      return mockChallenges.map(normalizeChallenge)
    }
  },

  /**
   * Fetch specific challenge details
   * @param {string|number} challengeId
   * @returns {Promise<Object>} Normalized challenge detailed object
   */
  async getChallenge(challengeId) {
    try {
      const response = await api.get(`/challenges/${challengeId}`)
      return normalizeChallenge(response.data)
    } catch (err) {
      if (IS_DEMO_MODE) {
        const chal = mockChallenges.find((c) => c.id === challengeId)
        if (chal) return normalizeChallenge(chal)
      }
      throw err
    }
  },

  /**
   * Fetch global scoreboard from backend
   * @returns {Promise<Array>} List of ranked players
   */
  async getScoreboard() {
    const response = await api.get('/scoreboard')
    return Array.isArray(response.data) ? response.data : (response.data?.players || [])
  },

  /**
   * Fetch active instances for the current authenticated user
   * Endpoint: GET /instances
   * @returns {Promise<Array>} Normalized list of active instances
   */
  async getInstances() {
    const response = await api.get('/instances')
    const list = Array.isArray(response.data) ? response.data : (response.data?.instances || [])
    return list.map((data) => ({
      ...data,
      id: data.id || data.instance_id,
      challenge_id: data.challenge_id || data.challengeId || data.defi_id,
      status: normalizeInstanceStatus(data.status || data.statut || 'en_ligne'),
      targetUrl: data.targetUrl || data.url_cible || data.url,
      date_expiration: data.date_expiration || data.expires_at || null,
      expires_in: computeRemainingSeconds(data)
    }))
  },

  /**
   * Start a dedicated Docker container instance for a given challenge
   * Endpoint: POST /instances
   * Propagates 409 Conflict errors explicitly (max 2 active instances quota)
   * @param {string|number} challengeId
   * @returns {Promise<Object>} Instance connection info (id, status, targetUrl, date_expiration, expires_in)
   */
  async startInstance(challengeId) {
    try {
      const response = await api.post('/instances', { challenge_id: challengeId }, { timeout: 45000 })
      const data = response.data || {}
      return {
        ...data,
        id: data.id || data.instance_id || challengeId,
        status: normalizeInstanceStatus(data.status || data.statut || 'en_ligne'),
        targetUrl: data.targetUrl || data.url_cible || data.url,
        date_expiration: data.date_expiration || data.expires_at || null,
        expires_in: computeRemainingSeconds(data)
      }
    } catch (err) {
      // 409 Conflict: Quota of 2 instances reached on the backend
      if (err.response && err.response.status === 409) {
        console.warn('[Challenge Service] Quota d\'instances atteint (HTTP 409 Conflict).')
        const quotaError = new Error(err.response.data?.detail || 'Limite atteinte : 2 instances actives maximum par joueur.')
        quotaError.status = 409
        quotaError.isConflict = true
        quotaError.isQuotaExceeded = true
        throw quotaError
      }
      throw err
    }
  },

  /**
   * Extend the running duration of an active Docker instance (+30 min)
   * Target endpoint: POST /instances/${instanceId}/extend
   * Propagates 409 Conflict errors explicitly (3h ceiling reached)
   * @param {string|number} instanceId
   * @returns {Promise<Object>} Updated instance metadata
   */
  async extendInstance(instanceId) {
    try {
      const response = await api.post(`/instances/${instanceId}/extend`)
      const data = response.data || {}
      return {
        ...data,
        status: normalizeInstanceStatus(data.status || data.statut || 'en_ligne'),
        date_expiration: data.date_expiration || data.expires_at || null,
        expires_in: computeRemainingSeconds(data)
      }
    } catch (err) {
      if (err.response && err.response.status === 409) {
        console.warn('[Challenge Service] Plafond de prolongation atteint (HTTP 409 Conflict).')
        const quotaError = new Error(
          err.response.data?.detail || 'Plafond de 3 heures atteint : impossible de prolonger davantage cette instance.'
        )
        quotaError.status = 409
        quotaError.isConflict = true
        throw quotaError
      }
      throw err
    }
  },

  /**
   * Stop an active Docker container instance
   * @param {string|number} instanceId
   * @returns {Promise<Object>} Status message
   */
  async stopInstance(instanceId) {
    const response = await api.post(`/instances/${instanceId}/stop`)
    return response.data
  },

  /**
   * Submit flag for verification
   * @param {string|number} challengeId
   * @param {string} flag
   * @returns {Promise<Object>} Result (is_valid, points_awarded)
   */
  async submitFlag(challengeId, flag) {
    try {
      const response = await api.post(`/challenges/${challengeId}/flag`, {
        flag,
      })
      return response.data
    } catch (err) {
      if (IS_DEMO_MODE) {
        const chal = mockChallenges.find((c) => c.id === challengeId)
        if (chal && chal.flag) {
          const isValid = flag.trim() === chal.flag
          return {
            is_valid: isValid,
            points_awarded: isValid ? chal.points : 0,
            message: isValid ? 'Flag validé avec succès !' : 'Flag incorrect.'
          }
        }
      }
      throw err
    }
  },

  // ==========================================
  // ADMIN CRUD OPERATIONS
  // ==========================================

  async createChallenge(payload) {
    try {
      const response = await api.post('/admin/challenges', payload)
      return normalizeChallenge(response.data)
    } catch (err) {
      if (!IS_DEMO_MODE) throw err
      console.warn('[Admin Service / Demo Fallback] Création en mode résilient local.')
      return {
        ...payload,
        id: payload.id || `chal-${Date.now().toString(36)}`,
        solvedPercent: 0,
        author: payload.author || 'Admin',
        targetUrl: payload.targetUrl || `https://${Math.random().toString(36).substring(2, 10)}.chal.ctf.upjv.local`,
        borderAccent: 'border-emerald-500/80',
        badgeColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
      }
    }
  },

  async updateChallenge(id, payload) {
    try {
      const response = await api.put(`/admin/challenges/${id}`, payload)
      return normalizeChallenge(response.data)
    } catch (err) {
      if (!IS_DEMO_MODE) throw err
      console.warn('[Admin Service / Demo Fallback] Mise à jour en mode résilient local.')
      return { id, ...payload }
    }
  },

  async deleteChallenge(id) {
    try {
      const response = await api.delete(`/admin/challenges/${id}`)
      return response.data
    } catch (err) {
      if (!IS_DEMO_MODE) throw err
      console.warn('[Admin Service / Demo Fallback] Suppression en mode résilient local.')
      return { success: true, id }
    }
  },

  async toggleChallengeStatus(id, isActive) {
    try {
      const response = await api.patch(`/admin/challenges/${id}/status`, {
        is_active: isActive,
      })
      return response.data
    } catch (err) {
      if (!IS_DEMO_MODE) throw err
      console.warn('[Admin Service / Demo Fallback] Changement de statut en mode résilient local.')
      return { id, isActive }
    }
  }
}

export default challengeService
