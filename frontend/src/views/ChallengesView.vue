<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import challengeService, {
  INSTANCE_STATUS_META,
  normalizeInstanceStatus,
  computeRemainingSeconds,
} from '../services/challengeService'
import { sharedChallenges, OFFICIAL_CATEGORIES } from '../data/mockChallenges'
import { useNotificationStore } from '../stores/notificationStore'
import { useUserStore } from '../stores/userStore'
import wsService from '../services/wsService'
import { IS_DEMO_MODE } from '../config/env'

const route = useRoute()
const router = useRouter()
const notifStore = useNotificationStore()
const userStore = useUserStore()

// ==========================================
// 1. DATA: ACTIVE CHALLENGES CATALOG (V1: web & fichier only, vpn excluded)
// ==========================================
const apiChallenges = ref([])
const isLoadingChallenges = ref(false)
const challengesLoadError = ref('')

const challenges = computed(() => {
  const source = IS_DEMO_MODE ? sharedChallenges.value : apiChallenges.value
  return source.filter((c) => c.isActive !== false && c.type_acces !== 'vpn')
})

const selectedChallenge = ref(IS_DEMO_MODE ? challenges.value[0] || null : null)
const challengeDetailRef = ref(null)
const selectedCategoryFilter = ref('ALL')
const searchFilter = ref(typeof route.query.q === 'string' ? route.query.q : '')
const flagInput = ref('')
const flagFeedback = ref({ message: '', type: '' })

function applyRouteChallengeSelection() {
  const rawId = typeof route.query.challenge === 'string' ? route.query.challenge.trim() : ''
  const rawQ = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  const rawCategory = typeof route.query.category === 'string' ? route.query.category.trim() : ''
  searchFilter.value = rawQ

  if (rawId && challenges.value.length > 0) {
    const found = challenges.value.find((c) => String(c.id) === rawId)
    if (found) {
      selectedCategoryFilter.value = 'ALL'
      selectChallenge(found)
      return true
    }
  }
  if (rawQ && filteredChallenges.value.length > 0) {
    selectedCategoryFilter.value = 'ALL'
    selectChallenge(filteredChallenges.value[0])
    return true
  }
  // Arrivée depuis « Choisis ton terrain de jeu » : /challenges?category=Crypto
  if (rawCategory && OFFICIAL_CATEGORIES.includes(rawCategory)) {
    selectedCategoryFilter.value = rawCategory
    if (filteredChallenges.value.length > 0) {
      selectChallenge(filteredChallenges.value[0])
      return true
    }
  }
  return false
}

function clearSearchFilter() {
  searchFilter.value = ''
  if (route.query.q) {
    const nextQuery = { ...route.query }
    delete nextQuery.q
    router.replace({ path: '/challenges', query: nextQuery })
  }
}

watch(
  () => [route.query.challenge, route.query.q, route.query.category],
  () => {
    applyRouteChallengeSelection()
  },
)

let unsubscribeWs = null

onMounted(async () => {
  unsubscribeWs = wsService.onMessage((event) => {
    handleRealtimeValidationEvent(event)
  })

  if (!IS_DEMO_MODE) {
    isLoadingChallenges.value = true
    challengesLoadError.value = ''
    try {
      apiChallenges.value = await challengeService.getChallenges()
      if (!applyRouteChallengeSelection() && challenges.value.length > 0) {
        selectedChallenge.value = challenges.value[0]
      }
      await syncActiveInstances()
    } catch (err) {
      challengesLoadError.value =
        err?.response?.data?.detail ||
        'Impossible de charger le catalogue des défis depuis le serveur.'
      apiChallenges.value = []
    } finally {
      isLoadingChallenges.value = false
    }
  }
})

const UPCOMING_CATEGORIES = new Set(['Réseau', 'Système'])

const UPCOMING_PREVIEW_CHALLENGES = [
  {
    id: 'preview-reseau-1',
    category: 'Réseau',
    title: 'Analyse de trames réseau',
    difficulty: 1,
    description: "Observation d'une capture de trafic et identification d'informations échangées.",
    badge: 'Bientôt disponible (SAE6)',
    borderAccent: 'border-emerald-500/30',
  },
  {
    id: 'preview-reseau-2',
    category: 'Réseau',
    title: 'Filtrage et routage VLAN',
    difficulty: 2,
    description: "Vérification d'une configuration pare-feu et diagnostic de segmentation réseau.",
    badge: 'Bientôt disponible (SAE6)',
    borderAccent: 'border-emerald-500/30',
  },
  {
    id: 'preview-systeme-1',
    category: 'Système',
    title: 'Audit des permissions Linux',
    difficulty: 2,
    description: "Contrôle des droits d'accès sur les fichiers et binaires système.",
    badge: 'Bientôt disponible (SAE6)',
    borderAccent: 'border-[#ff3e3e]/30',
  },
  {
    id: 'preview-systeme-2',
    category: 'Système',
    title: 'Analyse de tâches planifiées',
    difficulty: 3,
    description: "Inspection des services d'arrière-plan et des scripts d'administration.",
    badge: 'Bientôt disponible (SAE6)',
    borderAccent: 'border-[#ff3e3e]/30',
  },
]

const categoriesList = [
  { label: 'Tous', value: 'ALL', comingSoon: false },
  ...OFFICIAL_CATEGORIES.map((c) => ({
    label: c,
    value: c,
    comingSoon: UPCOMING_CATEGORIES.has(c),
  })),
]

const filteredChallenges = computed(() => {
  const byCategory =
    selectedCategoryFilter.value === 'ALL'
      ? challenges.value
      : challenges.value.filter((c) => c.category === selectedCategoryFilter.value)

  const q = searchFilter.value.trim().toLowerCase()
  if (!q) return byCategory
  return byCategory.filter((c) => {
    const title = (c.title || c.titre || '').toLowerCase()
    const cat = (c.category || c.categorie || '').toLowerCase()
    const desc = (c.description || '').toLowerCase()
    return title.includes(q) || cat.includes(q) || desc.includes(q)
  })
})

const filteredPreviewChallenges = computed(() => {
  if (selectedCategoryFilter.value === 'ALL') {
    return UPCOMING_PREVIEW_CHALLENGES
  }
  if (UPCOMING_CATEGORIES.has(selectedCategoryFilter.value)) {
    return UPCOMING_PREVIEW_CHALLENGES.filter((c) => c.category === selectedCategoryFilter.value)
  }
  return []
})

const selectChallenge = (chal) => {
  clearActiveTimer()
  selectedChallenge.value = chal
  flagInput.value = ''
  flagFeedback.value = { message: '', type: '' }
  quotaAlertMessage.value = ''

  const existing = runningInstances.value.get(chal.id)
  if (
    existing &&
    (existing.status === 'creation' || existing.status === 'en_ligne') &&
    existing.date_expiration
  ) {
    startActiveCountdown(chal.id)
  }

  nextTick(() => {
    if (challengeDetailRef.value && typeof challengeDetailRef.value.scrollIntoView === 'function') {
      challengeDetailRef.value.scrollIntoView({ behavior: 'smooth', block: 'start' })
    } else if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  })
}

// ==========================================
// 2. DOCKER INSTANCES MANAGEMENT & QUOTA (MAX 2)
// ==========================================
// Map: challengeId -> { id, status, date_expiration, remainingSeconds, targetUrl }
const runningInstances = ref(new Map())
const loadingChallengeIds = ref(new Set())
const lastStatusByChallenge = ref(new Map()) // Tracks 'arretee' | 'expiree' | 'erreur'
const quotaAlertMessage = ref('')
let activeTimerInterval = null
let startupPollInterval = null

function clearActiveTimer() {
  if (activeTimerInterval) {
    clearInterval(activeTimerInterval)
    activeTimerInterval = null
  }
}

function clearStartupPolling() {
  if (startupPollInterval) {
    clearInterval(startupPollInterval)
    startupPollInterval = null
  }
}

function ensureStartupPolling() {
  if (IS_DEMO_MODE) return
  const hasStartingInstance = Array.from(runningInstances.value.values()).some(
    (inst) => inst.status === 'creation',
  )

  if (hasStartingInstance && !startupPollInterval) {
    startupPollInterval = setInterval(() => {
      syncActiveInstances()
    }, 2000)
  } else if (!hasStartingInstance && startupPollInterval) {
    clearStartupPolling()
  }
}

function startActiveCountdown(chalId) {
  clearActiveTimer()
  const instance = runningInstances.value.get(chalId)
  if (!instance || !instance.date_expiration) return
  if (instance.status !== 'creation' && instance.status !== 'en_ligne') return

  const updateTick = () => {
    const current = runningInstances.value.get(chalId)
    if (!current || !current.date_expiration) {
      clearActiveTimer()
      return
    }
    const remaining = computeRemainingSeconds({ date_expiration: current.date_expiration }, 0)
    current.remainingSeconds = remaining

    if (remaining <= 0) {
      clearActiveTimer()
      runningInstances.value.delete(chalId)
      lastStatusByChallenge.value.set(chalId, 'expiree')
      ensureStartupPolling()
      const chalObj = challenges.value.find((c) => c.id === chalId)
      notifStore.addNotification({
        id: Date.now(),
        title: 'INSTANCE EXPIRÉE',
        category: 'FIRST_BLOOD',
        message: `L'instance pour "${chalObj?.title || chalId}" a expiré.`,
        timestamp: new Date().toLocaleTimeString('fr-FR', {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        }),
      })
    }
  }

  updateTick()
  if (runningInstances.value.has(chalId)) {
    activeTimerInterval = setInterval(updateTick, 1000)
  }
}

function markInstanceStoppedLocally(chalId, endStatus = 'arretee') {
  if (selectedChallenge.value?.id === chalId) {
    clearActiveTimer()
  }
  runningInstances.value.delete(chalId)
  lastStatusByChallenge.value.set(chalId, endStatus)
  ensureStartupPolling()
}

function mapRawStatus(rawStatus) {
  if (rawStatus === 'demarrage' || rawStatus === 'creation') return 'creation'
  if (rawStatus === 'active' || rawStatus === 'en_ligne') return 'en_ligne'
  return normalizeInstanceStatus(rawStatus || 'en_ligne')
}

async function syncActiveInstances() {
  if (IS_DEMO_MODE) return
  try {
    const list = await challengeService.getInstances()
    const nextMap = new Map()
    for (const inst of list) {
      const chalId = inst.challenge_id
      const normalized = mapRawStatus(inst.status)
      if (chalId && (normalized === 'creation' || normalized === 'en_ligne')) {
        const prev = runningInstances.value.get(chalId)
        const exp =
          inst.date_expiration ||
          new Date(Date.now() + (inst.expires_in || INITIAL_DURATION_SECONDS) * 1000).toISOString()
        const url = inst.targetUrl || inst.url_cible || inst.url

        nextMap.set(chalId, {
          id: inst.id || chalId,
          status: normalized,
          date_expiration: exp,
          remainingSeconds: computeRemainingSeconds({ date_expiration: exp }, 0),
          targetUrl: url,
        })

        // Notify once when instance transitions from 'creation' (demarrage) to 'en_ligne'
        if (prev && prev.status === 'creation' && normalized === 'en_ligne' && url) {
          notifStore.addNotification({
            id: Date.now(),
            title: 'INSTANCE EN LIGNE',
            category: 'FLAG_SOLVED',
            message: `Environnement prêt : ${url}`,
            timestamp: new Date().toLocaleTimeString('fr-FR', {
              hour: '2-digit',
              minute: '2-digit',
              second: '2-digit',
            }),
          })
        }
      }
    }
    runningInstances.value = nextMap
    ensureStartupPolling()

    if (selectedChallenge.value && nextMap.has(selectedChallenge.value.id)) {
      startActiveCountdown(selectedChallenge.value.id)
    } else {
      clearActiveTimer()
    }
  } catch {
    // Silent if /instances list endpoint is unavailable
  }
}

function handleRealtimeValidationEvent(event) {
  if (!event || !event.data) return
  const isValidation =
    (event.type === 'NOTIFICATION' &&
      (event.data.category === 'FLAG_SOLVED' || event.data.category === 'FIRST_BLOOD')) ||
    event.type === 'SCORE_UPDATE' ||
    event.type === 'FLAG_VALIDATED'

  if (!isValidation) return

  const eventUser = event.data.player || event.data.username
  if (userStore.isAuthenticated && eventUser && eventUser !== userStore.username) {
    return
  }

  const eventChalRef = event.data.challenge_id || event.data.challenge || event.data.challengeTitle
  for (const chalId of runningInstances.value.keys()) {
    const chalObj = challenges.value.find((c) => c.id === chalId)
    if (eventChalRef === chalId || (chalObj && eventChalRef && chalObj.title === eventChalRef)) {
      markInstanceStoppedLocally(chalId, 'arretee')
      syncActiveInstances()
      break
    }
  }
}

const MAX_DURATION_SECONDS = 10800 // 3 hours ceiling (10800s)
const INITIAL_DURATION_SECONDS = 3600 // 60 minutes default fallback

const getFallbackDurationSeconds = (chal) => (chal?.timeoutMinutes || 60) * 60

// Check current challenge instance status (PostgreSQL v1.4 enum)
const currentInstanceData = computed(() => {
  if (!selectedChallenge.value) return null
  return runningInstances.value.get(selectedChallenge.value.id) || null
})

const currentInstanceStatus = computed(() => {
  if (!selectedChallenge.value) return 'arretee'
  if (loadingChallengeIds.value.has(selectedChallenge.value.id)) return 'creation'
  if (currentInstanceData.value) return mapRawStatus(currentInstanceData.value.status || 'en_ligne')
  return lastStatusByChallenge.value.get(selectedChallenge.value.id) || 'arretee'
})

const currentStatusMeta = computed(() => {
  return INSTANCE_STATUS_META[currentInstanceStatus.value] || INSTANCE_STATUS_META.arretee
})

const isCurrentRunning = computed(() => currentInstanceStatus.value === 'en_ligne')
const isCurrentLoading = computed(() => currentInstanceStatus.value === 'creation')

// Dynamic formatted countdown (HH:MM:SS)
const formattedCountdown = computed(() => {
  const total = currentInstanceData.value
    ? Math.max(0, currentInstanceData.value.remainingSeconds)
    : INITIAL_DURATION_SECONDS
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  return [
    hours.toString().padStart(2, '0'),
    minutes.toString().padStart(2, '0'),
    seconds.toString().padStart(2, '0'),
  ].join(':')
})

const isMaxExtensionReached = computed(() => {
  if (!currentInstanceData.value) return false
  return currentInstanceData.value.remainingSeconds >= MAX_DURATION_SECONDS
})

// Format target HTTPS URL
const currentInstanceUrl = computed(() => {
  if (currentInstanceData.value && currentInstanceData.value.targetUrl) {
    return currentInstanceData.value.targetUrl
  }
  return selectedChallenge.value.targetUrl
})

/**
 * Start Docker Instance
 * Enforces strict quota of maximum 2 active instances per user
 */
const startInstance = async () => {
  const chalId = selectedChallenge.value.id
  if (isCurrentRunning.value || isCurrentLoading.value) return

  quotaAlertMessage.value = ''

  // QUOTA CHECK: Max 2 instances active simultaneously
  if (runningInstances.value.size >= 2) {
    const errorMsg = 'Limite atteinte : 2 instances actives maximum par joueur.'
    quotaAlertMessage.value = errorMsg

    // Red toast notification
    notifStore.addNotification({
      id: Date.now(),
      title: 'QUOTA DÉPASSÉ (409)',
      category: 'FIRST_BLOOD', // Red themed badge
      message: errorMsg,
      timestamp: new Date().toLocaleTimeString('fr-FR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      }),
    })
    return
  }

  // Set loading state
  loadingChallengeIds.value.add(chalId)

  try {
    // Attempt real backend FastAPI call (POST /instances)
    const res = await challengeService.startInstance(chalId)
    console.info('[Docker / API] Réponse déploiement instance:', res)

    const targetUrl =
      res?.targetUrl || res?.url_cible || res?.url || selectedChallenge.value.targetUrl
    const expiresAt =
      res?.date_expiration ||
      res?.expires_at ||
      new Date(
        Date.now() +
          computeRemainingSeconds(res, getFallbackDurationSeconds(selectedChallenge.value)) * 1000,
      ).toISOString()
    const status = mapRawStatus(res?.status || 'en_ligne')

    if (status === 'erreur') {
      lastStatusByChallenge.value.set(chalId, 'erreur')
      loadingChallengeIds.value.delete(chalId)
      quotaAlertMessage.value = 'Erreur lors du déploiement du conteneur sur la VM 2.'
      return
    }

    createLocalInstance(chalId, targetUrl, expiresAt, res?.id || chalId, status)
  } catch (err) {
    // 409 Conflict: Do NOT fall back to mock — display backend error explicitly
    if (err.isQuotaExceeded || err.isConflict || err.status === 409) {
      const quotaMsg = err.message || 'Limite atteinte : 2 instances actives maximum par joueur.'
      quotaAlertMessage.value = quotaMsg

      notifStore.addNotification({
        id: Date.now(),
        title: 'QUOTA DÉPASSÉ (409)',
        category: 'FIRST_BLOOD',
        message: quotaMsg,
        timestamp: new Date().toLocaleTimeString('fr-FR', {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        }),
      })
      loadingChallengeIds.value.delete(chalId)
      return
    }

    if (!IS_DEMO_MODE) {
      const apiErrMsg =
        err?.response?.data?.detail || err?.message || "Erreur lors du démarrage de l'instance."
      quotaAlertMessage.value = apiErrMsg
      lastStatusByChallenge.value.set(chalId, 'erreur')
      loadingChallengeIds.value.delete(chalId)
      return
    }

    // Resilient Fallback: only in Demo Mode
    console.warn(
      `[Docker / Demo Fallback] Backend indisponible (${err.message}). Déploiement en mode simulation locale.`,
    )

    const fallbackDuration = getFallbackDurationSeconds(selectedChallenge.value)
    setTimeout(() => {
      const exp = new Date(Date.now() + fallbackDuration * 1000).toISOString()
      createLocalInstance(chalId, selectedChallenge.value.targetUrl, exp, chalId, 'en_ligne')
    }, 3000)
  }
}

function createLocalInstance(
  chalId,
  url,
  dateExpiration,
  instanceId = chalId,
  status = 'en_ligne',
) {
  loadingChallengeIds.value.delete(chalId)
  lastStatusByChallenge.value.delete(chalId)
  quotaAlertMessage.value = ''

  const expIso =
    dateExpiration || new Date(Date.now() + INITIAL_DURATION_SECONDS * 1000).toISOString()

  const normalizedStatus = mapRawStatus(status)
  const instanceObj = {
    id: instanceId,
    status: normalizedStatus,
    date_expiration: expIso,
    remainingSeconds: computeRemainingSeconds({ date_expiration: expIso }, 0),
    targetUrl: url,
  }

  runningInstances.value.set(chalId, instanceObj)
  ensureStartupPolling()

  if (selectedChallenge.value?.id === chalId) {
    startActiveCountdown(chalId)
  }

  // Only notify as ready when status is 'en_ligne' (not still in 'creation'/'demarrage')
  if (normalizedStatus === 'en_ligne') {
    notifStore.addNotification({
      id: Date.now(),
      title: 'INSTANCE EN LIGNE',
      category: 'FLAG_SOLVED',
      message: `Environnement prêt : ${url}`,
      timestamp: new Date().toLocaleTimeString('fr-FR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      }),
    })
  }
}

/**
 * Stop Docker Instance
 */
const stopInstance = async (chalId = selectedChallenge.value?.id, targetEndStatus = 'arretee') => {
  if (!chalId) return
  const instance = runningInstances.value.get(chalId)
  const instanceId = instance?.id || chalId

  markInstanceStoppedLocally(chalId, targetEndStatus)
  quotaAlertMessage.value = ''

  try {
    await challengeService.stopInstance(instanceId)
  } catch (err) {
    // Silent offline catch
  }
}

/**
 * Extend Docker Instance (+30 min / 1800s)
 * Ceiling: 3 hours (10800s) - Never falls back to mock on HTTP 409 Conflict
 */
const extendInstance = async () => {
  const chalId = selectedChallenge.value.id
  const instance = runningInstances.value.get(chalId)
  if (!instance) return

  quotaAlertMessage.value = ''

  if (instance.remainingSeconds >= MAX_DURATION_SECONDS) {
    const maxMsg = 'Plafond de 3 heures atteint : impossible de prolonger davantage cette instance.'
    quotaAlertMessage.value = maxMsg
    notifStore.addNotification({
      id: Date.now(),
      title: 'PLAFOND ATTEINT (409)',
      category: 'FIRST_BLOOD',
      message: maxMsg,
      timestamp: new Date().toLocaleTimeString('fr-FR', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      }),
    })
    return
  }

  try {
    const res = await challengeService.extendInstance(instance.id || chalId)
    const newExp =
      res?.date_expiration ||
      res?.expires_at ||
      new Date(
        Date.now() +
          Math.min(
            MAX_DURATION_SECONDS,
            computeRemainingSeconds(res, instance.remainingSeconds + 1800),
          ) *
            1000,
      ).toISOString()

    instance.date_expiration = newExp
    instance.remainingSeconds = Math.min(
      MAX_DURATION_SECONDS,
      computeRemainingSeconds({ date_expiration: newExp }, instance.remainingSeconds + 1800),
    )
    startActiveCountdown(chalId)
  } catch (err) {
    // 409 Conflict: Do NOT fall back to mock — display backend error explicitly
    if (err.isConflict || err.status === 409) {
      const conflictMsg =
        err.message ||
        'Plafond de 3 heures atteint : impossible de prolonger davantage cette instance.'
      quotaAlertMessage.value = conflictMsg
      notifStore.addNotification({
        id: Date.now(),
        title: 'PROLONGATION REFUSÉE (409)',
        category: 'FIRST_BLOOD',
        message: conflictMsg,
        timestamp: new Date().toLocaleTimeString('fr-FR', {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        }),
      })
      return
    }

    if (!IS_DEMO_MODE) {
      const apiErrMsg =
        err?.response?.data?.detail || err?.message || "Impossible de prolonger l'instance."
      quotaAlertMessage.value = apiErrMsg
      return
    }

    // Resilient fallback only in Demo Mode
    console.warn('[Docker / Demo Extend Fallback] Prolongation en mode résilient.')
    const nextSeconds = Math.min(MAX_DURATION_SECONDS, instance.remainingSeconds + 1800)
    instance.date_expiration = new Date(Date.now() + nextSeconds * 1000).toISOString()
    instance.remainingSeconds = nextSeconds
    startActiveCountdown(chalId)
  }

  notifStore.addNotification({
    id: Date.now(),
    title: 'INSTANCE PROLONGÉE',
    category: 'FLAG_SOLVED',
    message: 'Environnement prolongé de +30 minutes.',
    timestamp: new Date().toLocaleTimeString('fr-FR', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }),
  })
}

// ==========================================
// 3. FLAG VALIDATION
// ==========================================
const submitFlag = async () => {
  if (!flagInput.value.trim()) {
    flagFeedback.value = {
      message: 'Veuillez saisir un flag au format CTF{...}',
      type: 'warning',
    }
    return
  }

  const chalId = selectedChallenge.value.id

  try {
    const result = await challengeService.submitFlag(chalId, flagInput.value)
    const isValid = Boolean(result?.is_valid || result?.valid || result?.status === 'valid')
    if (isValid) {
      const alreadySolved = Boolean(result?.already_solved)
      const awardedPoints =
        typeof result?.points_awarded === 'number'
          ? result.points_awarded
          : alreadySolved
            ? 0
            : selectedChallenge.value.points

      flagFeedback.value = {
        message:
          result?.message ||
          (alreadySolved
            ? 'Flag valide ! Défi déjà résolu (aucun point supplémentaire).'
            : `Bravo ! Flag valide (+${awardedPoints} pts)`),
        type: 'success',
      }

      // Immediately stop local instance timer and mark as 'arretee' (backend destroys VM2 container)
      if (runningInstances.value.has(chalId) || loadingChallengeIds.value.has(chalId)) {
        loadingChallengeIds.value.delete(chalId)
        markInstanceStoppedLocally(chalId, 'arretee')
      }

      if (userStore.isAuthenticated && !alreadySolved) {
        const serverScore = result?.new_score ?? result?.score ?? result?.total_points
        userStore.addSolvedChallenge(selectedChallenge.value, serverScore)
        if (typeof serverScore !== 'number' && !IS_DEMO_MODE) {
          userStore.fetchProfile().catch(() => {})
        }
      }

      await syncActiveInstances()

      notifStore.addNotification({
        id: Date.now(),
        title: alreadySolved ? 'DÉFI DÉJÀ VALIDÉ' : 'FLAG VALIDÉ !',
        category: 'FLAG_SOLVED',
        message: alreadySolved
          ? `Flag correct pour "${selectedChallenge.value.title}" (déjà résolu, instance arrêtée).`
          : `Vous avez validé "${selectedChallenge.value.title}" (+${awardedPoints} pts).`,
        timestamp: new Date().toLocaleTimeString('fr-FR', {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        }),
      })
    } else {
      flagFeedback.value = {
        message:
          result?.message ||
          'Flag incorrect. Analysez attentivement les indices et les requêtes HTTP.',
        type: 'error',
      }
    }
  } catch (err) {
    flagFeedback.value = {
      message: err?.response?.data?.detail || 'Erreur lors de la validation du flag.',
      type: 'error',
    }
  }
}

// Cleanup active timer, startup polling & WebSocket subscription on unmount
onUnmounted(() => {
  clearActiveTimer()
  clearStartupPolling()
  if (unsubscribeWs) {
    unsubscribeWs()
  }
})
</script>

<template>
  <div class="space-y-8 font-inter text-slate-100 py-2">
    <!-- Loading / Error / Empty state when no challenge is loaded in production -->
    <div v-if="isLoadingChallenges" class="py-16 text-center font-mono text-xs text-[#7ec8ff]">
      Chargement du catalogue des défis...
    </div>
    <div
      v-else-if="challengesLoadError"
      class="bg-[#ff3e3e]/10 border border-[#ff3e3e]/50 rounded-lg p-6 text-center font-mono text-xs text-[#ff3e3e]"
    >
      {{ challengesLoadError }}
    </div>
    <div
      v-else-if="!selectedChallenge"
      class="bg-[#162545]/40 border border-[#333f59] rounded-lg p-12 text-center font-mono text-xs text-slate-400"
    >
      Aucun défi actif disponible dans le catalogue pour le moment.
    </div>

    <template v-else>
      <!-- Breadcrumb: 100% Web HTTPS Scope -->
      <nav
        ref="challengeDetailRef"
        class="scroll-mt-24 flex items-center space-x-2 text-xs font-mono font-semibold uppercase tracking-wider text-[#7ec8ff]"
      >
        <span class="text-slate-400">CATALOGUE</span>
        <span class="text-slate-600">&gt;</span>
        <span class="text-slate-400">{{ selectedChallenge.category.toUpperCase() }}</span>
        <span class="text-slate-600">&gt;</span>
        <span class="text-[#7ec8ff] font-bold">{{ selectedChallenge.title.toUpperCase() }}</span>
      </nav>

      <!-- Main 2-Columns Layout: Detail + Attack Environment -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <!-- ========================================== -->
        <!-- LEFT COLUMN (8 cols): ACTIVE CHALLENGE CARD -->
        <!-- ========================================== -->
        <div class="lg:col-span-8 space-y-6">
          <!-- Main Challenge View Box -->
          <div
            class="relative bg-[#162545]/40 border border-[#333f59] rounded-lg p-6 sm:p-8 backdrop-blur-sm"
          >
            <!-- Tech Brackets Accents -->
            <span
              class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-lg pointer-events-none"
            ></span>
            <span
              class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-lg pointer-events-none"
            ></span>
            <span
              class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-lg pointer-events-none"
            ></span>
            <span
              class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-lg pointer-events-none"
            ></span>

            <!-- Challenge Title -->
            <h1
              class="text-2xl sm:text-3xl font-black uppercase tracking-tight text-white font-inter mb-4"
            >
              {{ selectedChallenge.title }}
            </h1>

            <!-- Badges Bar -->
            <div class="flex flex-wrap items-center gap-3 font-mono text-xs mb-6">
              <!-- Category Badge -->
              <div
                class="px-3 py-1 rounded bg-[#162545] border border-[#333f59] text-slate-300 uppercase"
              >
                CATÉGORIE :
                <span class="text-[#7ec8ff] font-bold">{{ selectedChallenge.category }}</span>
                <span v-if="selectedChallenge.subcategory" class="text-slate-400">
                  • {{ selectedChallenge.subcategory }}</span
                >
              </div>

              <!-- Difficulty Badge (Yellow Stars) -->
              <div
                class="px-3 py-1 rounded bg-[#162545] border border-[#ffcc00]/60 text-[#ffcc00] flex items-center gap-1.5 font-bold"
              >
                <span>DIFFICULTÉ :</span>
                <span class="tracking-widest">
                  <template v-for="star in 5" :key="star">
                    {{ star <= selectedChallenge.difficulty ? '★' : '☆' }}
                  </template>
                </span>
              </div>

              <!-- Points Badge (Cyan) -->
              <div
                class="px-3 py-1 rounded bg-[#162545] border border-[#7ec8ff] text-[#7ec8ff] font-bold"
              >
                {{ selectedChallenge.points }} PTS
              </div>

              <!-- Author Badge (hidden if API returns no author) -->
              <div
                v-if="selectedChallenge.author"
                class="px-3 py-1 rounded bg-[#162545] border border-[#333f59] text-slate-400 uppercase"
              >
                PAR : <span class="text-slate-200">{{ selectedChallenge.author }}</span>
              </div>
            </div>

            <!-- Challenge Technical Description (Zero Lorem Ipsum) -->
            <div
              class="text-slate-300 text-sm leading-relaxed whitespace-pre-line mb-8 font-inter border-t border-[#333f59]/40 pt-6"
            >
              {{ selectedChallenge.description }}
            </div>

            <!-- Flag Submission Form -->
            <div class="space-y-3 border-t border-[#333f59]/60 pt-6">
              <div class="flex items-center gap-2">
                <span class="w-2 h-2 bg-[#ff3e3e]"></span>
                <label
                  for="flag-input"
                  class="text-xs font-bold text-slate-200 uppercase tracking-wider font-rajdhani"
                >
                  Soumettre le flag
                </label>
              </div>

              <div class="flex flex-col sm:flex-row gap-3">
                <input
                  id="flag-input"
                  v-model="flagInput"
                  type="text"
                  placeholder="CTF{votre_flag_ici}"
                  class="flex-1 bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-500 font-mono text-sm px-4 py-2.5 rounded focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
                  @keyup.enter="submitFlag"
                />
                <button
                  type="button"
                  class="bg-[#7ec8ff] hover:bg-white text-[#0a1a2f] font-rajdhani font-bold px-8 py-2.5 rounded text-sm tracking-wider uppercase transition-colors shadow cursor-pointer select-none"
                  @click="submitFlag"
                >
                  Valider
                </button>
              </div>

              <!-- Validation Feedback Alert -->
              <div
                v-if="flagFeedback.message"
                :class="[
                  flagFeedback.type === 'success'
                    ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/40'
                    : flagFeedback.type === 'error'
                      ? 'text-[#ff3e3e] bg-[#ff3e3e]/10 border-[#ff3e3e]/40'
                      : 'text-amber-400 bg-amber-500/10 border-amber-500/40',
                  'px-3 py-2 rounded border text-xs font-mono transition-all',
                ]"
              >
                {{ flagFeedback.message }}
              </div>
            </div>
          </div>

          <!-- ========================================== -->
          <!-- CATALOGUE LIST & FILTERING (100% Web HTTPS) -->
          <!-- ========================================== -->
          <div class="space-y-4 pt-4">
            <!-- Filters & Header Bar -->
            <div
              class="flex flex-wrap items-center justify-between gap-4 pb-2 border-b border-[#333f59]/60"
            >
              <div class="flex items-center gap-3">
                <h2 class="text-xl font-black text-white font-inter tracking-tight">
                  Catalogue des Défis V1
                </h2>
                <span
                  class="text-xs font-mono text-slate-400 bg-[#162545] px-2 py-0.5 rounded border border-[#333f59]"
                >
                  {{ filteredChallenges.length }}
                </span>
                <button
                  v-if="searchFilter.trim()"
                  type="button"
                  class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded bg-[#004e7a]/50 border border-[#7ec8ff]/60 text-[11px] font-mono text-[#7ec8ff] hover:bg-[#004e7a] hover:text-white transition-colors cursor-pointer"
                  title="Effacer le filtre de recherche"
                  @click="clearSearchFilter"
                >
                  <span>Recherche : « {{ searchFilter.trim() }} »</span>
                  <span aria-hidden="true">✕</span>
                </button>
              </div>

              <!-- Filter tabs -->
              <div
                class="flex flex-wrap items-center gap-1.5 font-rajdhani text-xs font-bold uppercase tracking-wider"
              >
                <button
                  v-for="cat in categoriesList"
                  :key="cat.value"
                  type="button"
                  :class="[
                    selectedCategoryFilter === cat.value
                      ? 'bg-[#004e7a] text-white border-[#7ec8ff]'
                      : 'bg-[#162545]/70 text-slate-300 border-[#333f59] hover:bg-[#162545] hover:text-white',
                    'px-3 py-1 rounded border transition-colors cursor-pointer inline-flex items-center gap-1.5',
                  ]"
                  @click="selectedCategoryFilter = cat.value"
                >
                  <span>{{ cat.label }}</span>
                  <span
                    v-if="cat.comingSoon"
                    class="text-[9px] font-mono font-bold px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-400/40 text-amber-300 tracking-normal"
                  >
                    Bientôt disponible
                  </span>
                </button>
              </div>
            </div>

            <!-- Challenges Grid -->
            <div
              v-if="filteredChallenges.length > 0"
              class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4"
            >
              <div
                v-for="chal in filteredChallenges"
                :key="chal.id"
                :class="[
                  chal.id === selectedChallenge.id
                    ? 'ring-2 ring-[#7ec8ff] bg-[#162545]/90'
                    : 'bg-[#162545]/40 hover:bg-[#162545]/70',
                  chal.borderAccent || 'border-[#333f59]',
                  'border rounded-lg p-4 transition-all duration-200 cursor-pointer flex flex-col justify-between group relative overflow-hidden',
                ]"
                @click="selectChallenge(chal)"
              >
                <div>
                  <div class="flex items-center justify-between gap-2 mb-2">
                    <span class="text-[11px] font-mono font-semibold text-slate-400 truncate">
                      {{ chal.category
                      }}<template v-if="chal.subcategory"> • {{ chal.subcategory }}</template>
                    </span>
                    <div class="flex items-center gap-2 shrink-0">
                      <span
                        v-if="runningInstances.has(chal.id)"
                        :class="[
                          runningInstances.get(chal.id)?.status === 'creation'
                            ? 'bg-amber-500/20 border-amber-500/50 text-amber-300'
                            : 'bg-emerald-500/20 border-emerald-500/50 text-emerald-400',
                          'inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-mono font-bold',
                        ]"
                      >
                        <span
                          :class="[
                            runningInstances.get(chal.id)?.status === 'creation'
                              ? 'bg-amber-400'
                              : 'bg-emerald-400',
                            'w-1.5 h-1.5 rounded-full animate-ping',
                          ]"
                        ></span>
                        {{
                          runningInstances.get(chal.id)?.status === 'creation'
                            ? 'DÉMARRAGE'
                            : 'ACTIVE'
                        }}
                      </span>
                      <span class="text-xs font-mono font-bold text-[#7ec8ff]">
                        {{ chal.points }} pts
                      </span>
                    </div>
                  </div>

                  <h3
                    class="text-sm font-bold text-white font-rajdhani group-hover:text-[#7ec8ff] transition-colors mb-2"
                  >
                    {{ chal.title }}
                  </h3>

                  <div
                    class="text-[11px] text-slate-400 line-clamp-2 leading-relaxed mb-3 font-inter"
                  >
                    {{ chal.description }}
                  </div>
                </div>

                <!-- Card Footer: Stats & Author -->
                <div
                  class="border-t border-[#333f59]/60 pt-2 flex items-center justify-between text-[10px] font-mono text-slate-400"
                >
                  <span>{{ chal.author ? `Par ${chal.author}` : 'Équipe Kraken' }}</span>
                  <span
                    v-if="chal.solvedPercent !== null && chal.solvedPercent !== undefined"
                    class="text-slate-300"
                  >
                    {{ chal.solvedPercent }}% validé
                  </span>
                  <span v-else class="text-[#ffcc00]">
                    Difficulté : {{ chal.difficulty || 1 }}/5
                  </span>
                </div>
              </div>
            </div>

            <!-- Empty State for Non-Preview Empty Categories -->
            <div
              v-else-if="filteredPreviewChallenges.length === 0"
              class="bg-[#162545]/30 border border-dashed border-[#333f59] rounded-xl p-10 text-center space-y-3"
            >
              <h3 class="text-lg font-bold text-white font-rajdhani uppercase tracking-wider">
                Aucun défi actif dans cette catégorie
              </h3>
              <p class="text-xs text-slate-400 font-mono max-w-md mx-auto">
                Aucun défi disponible pour le filtre sélectionné.
              </p>
            </div>

            <!-- Upcoming SAE6 Preview Section (Réseau & Système — Non-clickable, Zero API calls) -->
            <div
              v-if="filteredPreviewChallenges.length > 0"
              class="space-y-3 pt-4 border-t border-[#333f59]/50"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex items-center gap-2.5">
                  <span class="w-2 h-2 bg-amber-400"></span>
                  <h3
                    class="text-sm font-bold uppercase tracking-wider text-slate-200 font-rajdhani"
                  >
                    {{
                      selectedCategoryFilter === 'ALL'
                        ? 'Catégories Réseau & Système — Aperçu'
                        : `Catégorie ${selectedCategoryFilter} — Aperçu`
                    }}
                  </h3>
                </div>
                <span
                  class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-amber-500/10 border border-amber-400/40 text-[10px] font-mono font-bold text-amber-300 uppercase"
                >
                  <span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span>
                  Bientôt disponible (SAE6)
                </span>
              </div>

              <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <div
                  v-for="preview in filteredPreviewChallenges"
                  :key="preview.id"
                  aria-disabled="true"
                  :class="[
                    preview.borderAccent || 'border-[#333f59]',
                    'bg-[#162545]/25 border border-dashed rounded-lg p-4 flex flex-col justify-between relative overflow-hidden opacity-75 cursor-not-allowed select-none',
                  ]"
                >
                  <div>
                    <div class="flex items-center justify-between gap-2 mb-2">
                      <span class="text-[11px] font-mono font-semibold text-slate-400 truncate">
                        {{ preview.category }}
                      </span>
                      <span
                        class="shrink-0 px-2 py-0.5 rounded bg-amber-500/15 border border-amber-400/40 text-[10px] font-mono font-bold text-amber-300"
                      >
                        {{ preview.badge }}
                      </span>
                    </div>

                    <h4 class="text-sm font-bold text-slate-200 font-rajdhani mb-2">
                      {{ preview.title }}
                    </h4>

                    <p class="text-[11px] text-slate-400 leading-relaxed mb-3 font-inter">
                      {{ preview.description }}
                    </p>
                  </div>

                  <div
                    class="border-t border-[#333f59]/60 pt-2 flex items-center justify-between text-[10px] font-mono"
                  >
                    <span class="text-slate-500 uppercase">Aperçu verrouillé</span>
                    <span class="text-[#ffcc00]"> Difficulté : {{ preview.difficulty }}/5 </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- ========================================== -->
        <!-- RIGHT COLUMN (4 cols): ATTACK ENVIRONMENT OR FILE DOWNLOAD -->
        <!-- ========================================== -->
        <div class="lg:col-span-4 lg:sticky lg:top-24 space-y-4">
          <!-- MODE FICHIER : Ressource à analyser (Sans conteneur) -->
          <div
            v-if="selectedChallenge.type_acces === 'fichier'"
            class="relative bg-[#162545]/50 border border-[#333f59] rounded-lg p-6 backdrop-blur-sm space-y-6"
          >
            <!-- Tech Brackets Accents -->
            <span
              class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-lg pointer-events-none"
            ></span>
            <span
              class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-lg pointer-events-none"
            ></span>
            <span
              class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-lg pointer-events-none"
            ></span>
            <span
              class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-lg pointer-events-none"
            ></span>

            <div class="flex items-center justify-between border-b border-[#333f59]/60 pb-3">
              <h2
                class="text-sm font-bold text-white uppercase tracking-wider font-rajdhani flex items-center gap-2"
              >
                <span class="w-2 h-2 bg-amber-400"></span>
                Ressource à analyser
              </h2>
              <span
                class="text-[10px] font-mono text-amber-400 font-bold bg-amber-500/10 px-2 py-0.5 rounded border border-amber-500/30"
              >
                SANS CONTENEUR
              </span>
            </div>

            <div
              class="bg-[#050b14] border border-[#333f59]/80 rounded-md p-5 font-mono text-xs space-y-4 text-center"
            >
              <div
                class="w-12 h-12 mx-auto rounded-full bg-[#162545] border border-[#333f59] flex items-center justify-center text-amber-400"
              >
                <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
                  />
                </svg>
              </div>
              <div class="space-y-1.5">
                <div
                  class="text-slate-200 font-semibold font-rajdhani text-sm uppercase tracking-wide"
                >
                  Analyse Locale Hors-Ligne
                </div>
                <p class="text-[11px] text-slate-400 leading-relaxed">
                  Ce défi ne nécessite aucune instance Docker. Téléchargez l'artefact ci-dessous et
                  analysez-le sur votre poste pour extraire le flag.
                </p>
              </div>
              <div
                class="bg-[#0a1a2f] border border-[#333f59] rounded px-3 py-2 text-[11px] text-[#7ec8ff] truncate"
              >
                {{ selectedChallenge.fichier_url }}
              </div>
            </div>

            <a
              :href="selectedChallenge.fichier_url"
              download
              class="w-full bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] hover:opacity-90 text-white font-rajdhani font-bold py-3 rounded text-sm tracking-wider uppercase transition-all shadow cursor-pointer flex items-center justify-center gap-2"
            >
              <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2.5"
                  d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"
                />
              </svg>
              <span>Télécharger le fichier</span>
            </a>
          </div>

          <!-- MODE WEB : Environnement d'attaque Docker -->
          <template v-else>
            <!-- Quota / Ceiling Alert Box (HTTP 409 Conflict) -->
            <div
              v-if="quotaAlertMessage"
              class="bg-[#ff3e3e]/15 border-2 border-[#ff3e3e] rounded-lg p-4 text-xs font-mono text-white flex items-start gap-3 shadow-lg shadow-[#ff3e3e]/10"
            >
              <svg
                class="w-5 h-5 text-[#ff3e3e] shrink-0 mt-0.5"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2"
                  d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
                />
              </svg>
              <div>
                <div class="font-bold text-[#ff3e3e] uppercase font-rajdhani text-sm">
                  Action refusée (409 Conflict)
                </div>
                <p class="text-slate-200 mt-1">{{ quotaAlertMessage }}</p>
              </div>
            </div>

            <div
              class="relative bg-[#162545]/50 border border-[#333f59] rounded-lg p-6 backdrop-blur-sm space-y-6"
            >
              <!-- Tech Brackets Accents -->
              <span
                class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-lg pointer-events-none"
              ></span>
              <span
                class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-lg pointer-events-none"
              ></span>
              <span
                class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-lg pointer-events-none"
              ></span>
              <span
                class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-lg pointer-events-none"
              ></span>

              <!-- Panel Header with Active Instances Counter & PostgreSQL v1.4 Status Badge -->
              <div class="flex items-center justify-between border-b border-[#333f59]/60 pb-3">
                <h2
                  class="text-sm font-bold text-white uppercase tracking-wider font-rajdhani flex items-center gap-2"
                >
                  <span class="w-2 h-2 bg-[#7ec8ff]"></span>
                  Environnement d'attaque
                </h2>
                <div class="flex items-center gap-2 font-mono text-[10px]">
                  <span
                    class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded border font-bold uppercase"
                    :class="currentStatusMeta.badgeClass"
                  >
                    <span
                      class="w-1.5 h-1.5 rounded-full"
                      :class="currentStatusMeta.dotClass"
                    ></span>
                    <span>{{ currentStatusMeta.label }}</span>
                  </span>
                  <span
                    :class="[
                      runningInstances.size >= 2
                        ? 'text-[#ff3e3e] font-bold'
                        : 'text-[#7ec8ff] font-bold',
                      'px-1.5 py-0.5 rounded bg-[#0a1a2f] border border-[#333f59]',
                    ]"
                    title="Instances actives simultanées"
                  >
                    {{ runningInstances.size }} / 2
                  </span>
                </div>
              </div>

              <!-- Terminal Screen Container -->
              <div
                class="bg-[#050b14] border border-[#333f59]/80 rounded-md p-5 font-mono text-xs space-y-4 min-h-[220px] flex flex-col justify-center"
              >
                <!-- ---------------------------------------- -->
                <!-- STATE 1: ARRETEE / EXPIREE / ERREUR      -->
                <!-- ---------------------------------------- -->
                <div
                  v-if="!isCurrentRunning && !isCurrentLoading"
                  class="space-y-4 text-center py-2"
                >
                  <div
                    class="w-12 h-12 mx-auto rounded-full bg-[#162545] border flex items-center justify-center"
                    :class="
                      currentInstanceStatus === 'erreur'
                        ? 'border-[#ff3e3e] text-[#ff3e3e]'
                        : 'border-[#333f59] text-[#7ec8ff]'
                    "
                  >
                    <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        stroke-width="2"
                        d="M13 10V3L4 14h7v7l9-11h-7z"
                      />
                    </svg>
                  </div>
                  <div class="space-y-1">
                    <div
                      class="text-slate-200 font-semibold font-rajdhani text-sm uppercase tracking-wide"
                    >
                      <template v-if="currentInstanceStatus === 'expiree'"
                        >Instance Expirée</template
                      >
                      <template v-else-if="currentInstanceStatus === 'erreur'"
                        >Erreur de Déploiement</template
                      >
                      <template v-else>Instance Prête au Déploiement</template>
                    </div>
                    <div class="text-[11px] text-slate-400 leading-relaxed max-w-xs mx-auto">
                      Route HTTPS isolée via reverse proxy Traefik.<br />
                      <span class="text-slate-500"
                        >Durée standard :
                        {{ selectedChallenge.timeoutMinutes || 60 }} minutes.</span
                      >
                    </div>
                  </div>
                </div>

                <!-- ---------------------------------------- -->
                <!-- STATE 2: CREATION / DEMARRAGE (Lien bloqué) -->
                <!-- ---------------------------------------- -->
                <div v-else-if="isCurrentLoading" class="space-y-4 text-center py-4">
                  <div class="flex justify-center">
                    <!-- Tailwind Animated Spinner -->
                    <svg
                      class="animate-spin h-9 w-9 text-amber-400"
                      xmlns="http://www.w3.org/2000/svg"
                      fill="none"
                      viewBox="0 0 24 24"
                    >
                      <circle
                        class="opacity-25"
                        cx="12"
                        cy="12"
                        r="10"
                        stroke="currentColor"
                        stroke-width="4"
                      ></circle>
                      <path
                        class="opacity-75"
                        fill="currentColor"
                        d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
                      ></path>
                    </svg>
                  </div>
                  <div class="space-y-1.5">
                    <div
                      class="text-amber-400 font-bold font-rajdhani text-sm uppercase tracking-wider animate-pulse"
                    >
                      Démarrage de l'instance…
                    </div>
                    <div class="text-[10px] text-slate-400 font-mono">
                      Initialisation du conteneur isolé et routage Traefik. Le lien s'activera
                      automatiquement dès qu'il sera prêt.
                    </div>
                  </div>
                  <div
                    class="flex items-center justify-between text-slate-500 font-mono text-xs bg-[#0a1a2f]/60 p-3 rounded-lg border border-amber-500/30 select-none cursor-not-allowed"
                    title="En attente que l'instance soit prête"
                  >
                    <span class="truncate">{{
                      currentInstanceUrl || 'En attente de l’URL...'
                    }}</span>
                    <span class="text-[10px] uppercase text-amber-400 shrink-0 ml-2"
                      >Verrouillé</span
                    >
                  </div>
                </div>

                <!-- ---------------------------------------- -->
                <!-- STATE 3: EN_LIGNE (HTTPS Cliquable)      -->
                <!-- ---------------------------------------- -->
                <div v-else-if="isCurrentRunning" class="space-y-4">
                  <!-- Online status badge -->
                  <div class="flex items-center justify-between">
                    <div
                      class="flex items-center gap-2 text-emerald-400 font-bold tracking-wider uppercase"
                    >
                      <span class="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse"></span>
                      <span>En ligne</span>
                    </div>
                    <span
                      class="text-[10px] font-mono text-[#7ec8ff] uppercase bg-[#004e7a]/40 px-2 py-0.5 rounded border border-[#7ec8ff]/40"
                    >
                      HTTPS / TLS
                    </span>
                  </div>

                  <!-- Clickable Target URL (No Separate Port) -->
                  <div class="space-y-1.5 pt-1">
                    <div
                      class="text-[10px] text-slate-400 uppercase tracking-wider flex items-center justify-between"
                    >
                      <span>URL CIBLE (CLIQUABLE) :</span>
                      <span class="text-[#7ec8ff] text-[10px]">TRAEFIK ROUTED</span>
                    </div>
                    <a
                      :href="currentInstanceUrl"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="flex items-center justify-between text-slate-100 font-mono text-xs break-all bg-[#0a1a2f] p-3 rounded-lg border border-[#333f59] hover:border-[#7ec8ff] text-[#7ec8ff] hover:text-white transition-all group cursor-pointer"
                      title="Ouvrir le défi dans un nouvel onglet"
                    >
                      <span class="truncate font-semibold">{{ currentInstanceUrl }}</span>
                      <svg
                        class="w-4 h-4 shrink-0 ml-2 text-slate-400 group-hover:text-[#7ec8ff] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                      >
                        <path
                          stroke-linecap="round"
                          stroke-linejoin="round"
                          stroke-width="2"
                          d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"
                        />
                      </svg>
                    </a>
                  </div>
                </div>
              </div>

              <!-- Bottom Actions / Controls -->
              <div class="space-y-4">
                <!-- État 1 : Bouton "Démarrer l'instance" -->
                <button
                  v-if="!isCurrentRunning && !isCurrentLoading"
                  type="button"
                  class="w-full bg-[#004e7a] hover:bg-[#004e7a]/80 text-white border border-[#7ec8ff]/60 hover:border-[#7ec8ff] font-rajdhani font-bold py-3 rounded text-sm tracking-wider uppercase transition-all shadow cursor-pointer flex items-center justify-center gap-2"
                  @click="startInstance"
                >
                  <svg
                    class="w-4 h-4 text-[#7ec8ff]"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      stroke-width="2.5"
                      d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z"
                    />
                    <path
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      stroke-width="2"
                      d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                    />
                  </svg>
                  <span>Démarrer l'instance</span>
                </button>

                <!-- État 2 : Bouton désactivé avec Spinner tant que l'instance démarre -->
                <button
                  v-else-if="isCurrentLoading"
                  type="button"
                  disabled
                  class="w-full bg-[#162545] border border-amber-500/40 text-amber-300 font-rajdhani font-bold py-3 rounded text-sm tracking-wider uppercase flex items-center justify-center gap-3 cursor-not-allowed opacity-90"
                >
                  <svg
                    class="animate-spin h-4 w-4 text-amber-400"
                    xmlns="http://www.w3.org/2000/svg"
                    fill="none"
                    viewBox="0 0 24 24"
                  >
                    <circle
                      class="opacity-25"
                      cx="12"
                      cy="12"
                      r="10"
                      stroke="currentColor"
                      stroke-width="4"
                    ></circle>
                    <path
                      class="opacity-75"
                      fill="currentColor"
                      d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
                    ></path>
                  </svg>
                  <span>Démarrage de l'instance…</span>
                </button>

                <!-- État 3 : Vrai Compte à rebours dynamique + Boutons d'Action -->
                <div v-else-if="isCurrentRunning" class="space-y-4">
                  <!-- Real-time Dynamic Countdown (starts at 01:00:00) -->
                  <div class="text-center py-2 bg-[#0a1a2f]/70 border border-[#333f59] rounded-lg">
                    <div
                      class="text-[10px] font-mono uppercase text-slate-400 tracking-wider mb-0.5"
                    >
                      TEMPS RESTANT AVANT EXPIRATION
                    </div>
                    <div
                      class="font-mono text-3xl sm:text-4xl font-extrabold text-[#ff3e3e] tracking-widest drop-shadow-sm select-none"
                    >
                      {{ formattedCountdown }}
                    </div>
                  </div>

                  <!-- Action Controls: Prolonger (+30 min) & Arrêter -->
                  <div
                    class="grid grid-cols-2 gap-3 font-rajdhani font-bold text-xs uppercase tracking-wider"
                  >
                    <!-- Extend Button (+30 min) -->
                    <button
                      type="button"
                      :disabled="isMaxExtensionReached"
                      :class="[
                        isMaxExtensionReached
                          ? 'border-slate-600 text-slate-500 bg-[#0a1a2f] cursor-not-allowed'
                          : 'border-[#7ec8ff] bg-[#004e7a]/40 hover:bg-[#004e7a] text-[#7ec8ff] hover:text-white cursor-pointer shadow',
                        'py-2.5 px-2 rounded border transition-all text-center flex items-center justify-center gap-1.5',
                      ]"
                      :title="
                        isMaxExtensionReached
                          ? 'Plafond maximum atteint (3 heures max)'
                          : 'Ajouter 30 minutes au compte à rebours'
                      "
                      @click="extendInstance"
                    >
                      <svg
                        class="w-3.5 h-3.5 shrink-0"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                      >
                        <path
                          stroke-linecap="round"
                          stroke-linejoin="round"
                          stroke-width="2.5"
                          d="M12 6v6m0 0v6m0-6h6m-6 0H6"
                        />
                      </svg>
                      <span>{{ isMaxExtensionReached ? 'Max (3h)' : '+30 min' }}</span>
                    </button>

                    <!-- Stop Instance Button -->
                    <button
                      type="button"
                      class="border border-[#ff3e3e] bg-transparent hover:bg-[#ff3e3e]/20 text-[#ff3e3e] py-2.5 px-2 rounded transition-colors cursor-pointer text-center select-none"
                      @click="stopInstance(selectedChallenge.id)"
                    >
                      Arrêter
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>
