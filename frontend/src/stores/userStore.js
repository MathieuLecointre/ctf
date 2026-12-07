import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import authService from '../services/authService'
import { IS_DEMO_MODE } from '../config/env'

const DEMO_SOLVED_CHALLENGES = [
  {
    id: 'sqli-blind',
    title: 'SQL Injection — Blind (Booléenne & Temporelle)',
    category: 'Web',
    subcategory: 'Injection',
    points: 150,
    solvedAt: '20 Nov. 2026 • 14:22',
    badgeColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
  },
  {
    id: 'xss-stored',
    title: 'XSS Stockée — Bot Modérateur & Vol de Cookie',
    category: 'Web',
    subcategory: 'Client-Side',
    points: 100,
    solvedAt: '18 Nov. 2026 • 19:05',
    badgeColor: 'text-blue-400 bg-blue-500/10 border-blue-500/30'
  },
  {
    id: 'idor-profile',
    title: 'IDOR — API REST Étudiante Non Protégée',
    category: 'Web',
    subcategory: 'API & Auth',
    points: 50,
    solvedAt: '16 Nov. 2026 • 11:47',
    badgeColor: 'text-purple-400 bg-purple-500/10 border-purple-500/30'
  }
]

export const useUserStore = defineStore('user', () => {
  // State
  const isAuthenticated = ref(false)
  const username = ref('')
  const email = ref('')
  const score = ref(0)
  const rank = ref(null)
  const role = ref('joueur') // Strict default: never 'admin'
  const joinedAt = ref('')
  const isLoading = ref(false)

  // Getters
  const isAdmin = computed(() => role.value === 'admin')

  const solvedChallenges = ref(IS_DEMO_MODE ? [...DEMO_SOLVED_CHALLENGES] : [])

  function _applyUserPayload(data, fallbackEmail = '') {
    const userObj = data?.user || data || {}
    isAuthenticated.value = true
    username.value =
      userObj.username ||
      userObj.pseudo ||
      (fallbackEmail ? fallbackEmail.split('@')[0] : '')
    email.value = userObj.email || fallbackEmail
    score.value = userObj.score ?? 0
    rank.value = userObj.rank ?? userObj.rang ?? null
    // Role comes exclusively from backend API ('joueur' or 'admin')
    role.value = userObj.role || 'joueur'
    joinedAt.value = userObj.joined_at || userObj.created_at || ''
    if (Array.isArray(userObj.solved_challenges)) {
      solvedChallenges.value = userObj.solved_challenges
    }
  }

  /**
   * Login Action
   * Production (!IS_DEMO_MODE): strictly calls authService.login() and propagates errors (401/422/network).
   * Demo (IS_DEMO_MODE): falls back to mocked user if backend is unreachable.
   */
  async function login(credentials = {}) {
    isLoading.value = true

    try {
      const data = await authService.login(credentials.email, credentials.password)

      const token = data?.access_token || data?.token
      if (token) {
        localStorage.setItem('token', token)
      }

      _applyUserPayload(data, credentials.email)
      return data
    } catch (err) {
      if (!IS_DEMO_MODE) {
        // Strict production mode: never fall back to mock profile
        throw err
      }

      console.warn(
        `[Auth / Demo Fallback] Backend indisponible (${err.message}). Profil démo activé.`
      )
      await new Promise((resolve) => setTimeout(resolve, 1000))

      isAuthenticated.value = true
      username.value =
        credentials.username ||
        (credentials.email ? credentials.email.split('@')[0] : 'darkhack3r')
      email.value = credentials.email || 'darkhack3r@ctf-upjv.test'
      score.value = 750
      rank.value = 42
      role.value = 'joueur'
      joinedAt.value = '15 Octobre 2026'
      solvedChallenges.value = [...DEMO_SOLVED_CHALLENGES]
      localStorage.setItem('token', 'mock_jwt_token_upjv_session')
    } finally {
      isLoading.value = false
    }
  }

  /**
   * Register Action
   */
  async function register(userData = {}) {
    isLoading.value = true

    try {
      const data = await authService.register({
        email: userData.email,
        password: userData.password,
        username: userData.username
      })

      const token = data?.access_token || data?.token
      if (token) {
        localStorage.setItem('token', token)
        _applyUserPayload(data, userData.email)
      }
      return data
    } catch (err) {
      if (!IS_DEMO_MODE) {
        throw err
      }

      console.warn(
        `[Auth / Demo Fallback] Inscription simulée en mode démo (${err.message}).`
      )
      await new Promise((resolve) => setTimeout(resolve, 1000))

      isAuthenticated.value = true
      username.value =
        userData.username ||
        (userData.email ? userData.email.split('@')[0] : 'nouveau_joueur')
      email.value = userData.email || ''
      score.value = 0
      rank.value = null
      role.value = 'joueur'
      joinedAt.value = "Aujourd'hui"
      solvedChallenges.value = []
      localStorage.setItem('token', 'mock_jwt_token_upjv_session')
    } finally {
      isLoading.value = false
    }
  }

  /**
   * Toggle role (strictly restricted to IS_DEMO_MODE)
   */
  function toggleRole() {
    if (!IS_DEMO_MODE) return
    role.value = role.value === 'admin' ? 'joueur' : 'admin'
  }

  /**
   * Fetch current authenticated user profile (/auth/me)
   */
  async function fetchProfile() {
    try {
      const data = await authService.getProfile()
      if (data) {
        _applyUserPayload(data, email.value)
      }
      return data
    } catch (err) {
      if (!IS_DEMO_MODE) {
        throw err
      }
      console.warn('[Profile / Demo Fallback] Données de profil démo conservées.')
    }
  }

  function setScore(newScore) {
    if (typeof newScore === 'number' && !Number.isNaN(newScore)) {
      score.value = newScore
    }
  }

  function addSolvedChallenge(challenge, newAbsoluteScore = null) {
    const alreadySolved = solvedChallenges.value.some((c) => c.id === challenge.id)
    if (!alreadySolved) {
      solvedChallenges.value.unshift({
        id: challenge.id,
        title: challenge.title,
        category: challenge.category,
        subcategory: challenge.subcategory,
        points: challenge.points,
        solvedAt: "À l'instant",
        badgeColor: challenge.badgeColor || 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
      })
    }

    if (typeof newAbsoluteScore === 'number' && !Number.isNaN(newAbsoluteScore)) {
      score.value = newAbsoluteScore
    } else if (IS_DEMO_MODE && !alreadySolved) {
      score.value += challenge.points
    }
  }

  function logout() {
    authService.logout()
    isAuthenticated.value = false
    username.value = ''
    email.value = ''
    score.value = 0
    rank.value = null
    role.value = 'joueur'
    joinedAt.value = ''
    if (!IS_DEMO_MODE) {
      solvedChallenges.value = []
    }
  }

  return {
    isAuthenticated,
    username,
    email,
    score,
    rank,
    role,
    isAdmin,
    joinedAt,
    solvedChallenges,
    isLoading,
    login,
    register,
    logout,
    toggleRole,
    fetchProfile,
    fetchMe: fetchProfile,
    setScore,
    addSolvedChallenge
  }
})
