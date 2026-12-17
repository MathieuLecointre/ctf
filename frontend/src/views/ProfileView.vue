<script setup>
import { ref, computed, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { useUserStore } from '../stores/userStore'
import { sharedChallenges } from '../data/mockChallenges'
import challengeService from '../services/challengeService'
import authService from '../services/authService'
import { IS_DEMO_MODE } from '../config/env'

const userStore = useUserStore()
const prodChallenges = ref([])

// ==========================================
// TOTP 2FA MANAGEMENT STATE
// ==========================================
const twoFactorLoading = ref(false)
const twoFactorError = ref('')
const twoFactorSuccess = ref('')
const setupData = ref(null) // { secret, otpauth_uri, qr_code }
const enableCode = ref('')
const secretCopied = ref(false)

const showDisableForm = ref(false)
const disablePassword = ref('')
const disableCode = ref('')

const startTwoFactorSetup = async () => {
  twoFactorError.value = ''
  twoFactorSuccess.value = ''
  twoFactorLoading.value = true
  try {
    const data = await authService.setup2FA()
    setupData.value = data
    enableCode.value = ''
  } catch (err) {
    twoFactorError.value = err?.response?.data?.detail || 'Impossible de générer le QR code 2FA.'
  } finally {
    twoFactorLoading.value = false
  }
}

const confirmEnableTwoFactor = async () => {
  twoFactorError.value = ''
  twoFactorSuccess.value = ''
  const cleanCode = enableCode.value.replace(/\s+/g, '')
  if (!/^\d{6}$/.test(cleanCode)) {
    twoFactorError.value = 'Veuillez saisir le code à 6 chiffres affiché sur votre application.'
    return
  }

  twoFactorLoading.value = true
  try {
    const res = await authService.enable2FA(cleanCode)
    userStore.setTotpStatus(true)
    setupData.value = null
    enableCode.value = ''
    twoFactorSuccess.value = res?.message || 'Authentification à deux facteurs activée.'
  } catch (err) {
    twoFactorError.value =
      err?.response?.data?.detail ||
      'Code invalide. Vérifiez l’heure de votre appareil et réessayez.'
  } finally {
    twoFactorLoading.value = false
  }
}

const copySecret = async () => {
  if (!setupData.value?.secret) return
  try {
    await navigator.clipboard.writeText(setupData.value.secret)
    secretCopied.value = true
    setTimeout(() => {
      secretCopied.value = false
    }, 2000)
  } catch {
    // Fallback silent
  }
}

const openDisableForm = () => {
  showDisableForm.value = true
  twoFactorError.value = ''
  twoFactorSuccess.value = ''
}

const cancelDisableForm = () => {
  showDisableForm.value = false
  disablePassword.value = ''
  disableCode.value = ''
  twoFactorError.value = ''
}

const submitDisableTwoFactor = async () => {
  twoFactorError.value = ''
  twoFactorSuccess.value = ''
  if (!disablePassword.value) {
    twoFactorError.value = 'Veuillez saisir votre mot de passe actuel.'
    return
  }

  twoFactorLoading.value = true
  try {
    const res = await authService.disable2FA(disablePassword.value, disableCode.value)
    userStore.setTotpStatus(false)
    showDisableForm.value = false
    disablePassword.value = ''
    disableCode.value = ''
    twoFactorSuccess.value = res?.message || 'Authentification à deux facteurs désactivée.'
  } catch (err) {
    if (err?.response?.status === 403) {
      twoFactorError.value = 'La 2FA est obligatoire pour les comptes administrateurs.'
    } else {
      twoFactorError.value = err?.response?.data?.detail || 'Mot de passe ou code TOTP incorrect.'
    }
  } finally {
    twoFactorLoading.value = false
  }
}

onMounted(async () => {
  try {
    await userStore.fetchProfile()
  } catch {
    // Profile fetch error handled gracefully
  }
  if (!IS_DEMO_MODE) {
    try {
      prodChallenges.value = await challengeService.getChallenges()
    } catch {
      prodChallenges.value = []
    }
  }
})

// Active V1 challenges only
const activeChallenges = computed(() => {
  const source = IS_DEMO_MODE ? sharedChallenges.value : prodChallenges.value
  return source.filter((c) => c.isActive !== false && c.type_acces !== 'vpn')
})

// Total available challenges count
const totalChallengesCount = computed(() => activeChallenges.value.length)
const solvedCount = computed(() => userStore.solvedChallenges.length)
const completionRate = computed(() => {
  if (!totalChallengesCount.value) return 0
  return Math.round((solvedCount.value / totalChallengesCount.value) * 100)
})

// Dynamic category progress based on official DB categories
const categoriesProgress = computed(() => {
  const groups = [
    { key: 'Web', label: 'Web (HTTPS / Traefik V1)', icon: 'browser', v1Ready: true },
    { key: 'Crypto', label: 'Crypto (Fichiers V1)', icon: 'lock', v1Ready: true },
    { key: 'Forensic', label: 'Forensic (Fichiers V1)', icon: 'key', v1Ready: true },
    { key: 'Réseau', label: 'Réseau (Disponible en V2 — OpenVPN)', icon: 'server', v1Ready: false },
    {
      key: 'Système',
      label: 'Système (Disponible en V2 — OpenVPN)',
      icon: 'terminal',
      v1Ready: false,
    },
  ]

  return groups.map((g) => {
    const totalInCat = activeChallenges.value.filter((c) => c.category === g.key).length
    const solvedInCat = userStore.solvedChallenges.filter((c) => c.category === g.key).length
    const percent = totalInCat > 0 ? Math.round((solvedInCat / totalInCat) * 100) : 0

    return {
      name: g.label,
      total: totalInCat,
      solved: solvedInCat,
      percent,
      icon: g.icon,
      v1Ready: g.v1Ready,
    }
  })
})
</script>

<template>
  <div class="space-y-10 font-inter text-slate-100 py-4">
    <!-- Mandatory 2FA Banner for Admins -->
    <div
      v-if="userStore.totpSetupRequired"
      class="bg-[#ff3e3e]/15 border-2 border-[#ff3e3e] rounded-xl p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-lg shadow-[#ff3e3e]/10"
    >
      <div class="flex items-start gap-3">
        <svg
          class="w-6 h-6 text-[#ff3e3e] shrink-0 mt-0.5"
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
          <div class="font-rajdhani font-bold uppercase text-sm text-[#ff3e3e] tracking-wider">
            Configuration 2FA Administrateur Requise
          </div>
          <p class="text-xs text-slate-200 font-mono mt-0.5">
            La double authentification TOTP est obligatoire pour votre rôle administrateur.
            Activez-la dans le panneau « Sécurité 2FA (TOTP) » ci-dessous.
          </p>
        </div>
      </div>
      <a
        href="#totp-security-card"
        class="px-4 py-2 rounded-lg bg-[#ff3e3e] hover:bg-[#ff3e3e]/90 text-white font-rajdhani font-bold text-xs uppercase tracking-wider shrink-0 text-center"
      >
        Configurer maintenant
      </a>
    </div>

    <!-- ========================================== -->
    <!-- 1. HERO PROFIL & INFORMATIONS JOUEUR       -->
    <!-- ========================================== -->
    <section
      class="relative bg-[#162545]/50 border border-[#333f59] rounded-xl p-6 sm:p-8 backdrop-blur-md shadow-2xl"
    >
      <!-- Tech Corner Brackets -->
      <span
        class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-xl pointer-events-none"
      ></span>
      <span
        class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-xl pointer-events-none"
      ></span>
      <span
        class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-xl pointer-events-none"
      ></span>
      <span
        class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-xl pointer-events-none"
      ></span>

      <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-8">
        <!-- Identity / Avatar & Details -->
        <div class="flex items-center gap-6">
          <!-- Cyber Avatar -->
          <div class="relative">
            <div
              class="w-20 h-20 sm:w-24 sm:h-24 rounded-2xl bg-gradient-to-tr from-[#004e7a] via-[#162545] to-[#7ec8ff] p-[2px] shadow-lg shadow-[#004e7a]/30"
            >
              <div
                class="w-full h-full bg-[#0a1a2f] rounded-[14px] flex flex-col items-center justify-center font-mono"
              >
                <span
                  class="text-2xl sm:text-3xl font-black text-transparent bg-clip-text bg-gradient-to-r from-[#7ec8ff] to-white"
                >
                  0x
                </span>
                <span class="text-[9px] uppercase tracking-widest text-[#7ec8ff]">HACKER</span>
              </div>
            </div>
            <!-- Online status badge -->
            <span
              class="absolute -bottom-1 -right-1 w-4 h-4 bg-emerald-500 border-2 border-[#0a1a2f] rounded-full animate-pulse"
              title="Session active"
            ></span>
          </div>

          <!-- User Details -->
          <div class="space-y-1.5">
            <div class="flex flex-wrap items-center gap-3">
              <h1 class="text-2xl sm:text-3xl font-black text-white font-inter tracking-tight">
                {{ userStore.username }}
              </h1>
              <span
                class="px-2.5 py-0.5 rounded-full bg-[#004e7a]/40 border border-[#7ec8ff]/40 text-[#7ec8ff] font-mono text-[10px] font-bold uppercase tracking-wider"
              >
                {{ userStore.isAdmin ? 'Administrateur' : 'Auditeur V1' }}
              </span>
              <span
                v-if="userStore.totpEnabled"
                class="px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 font-mono text-[10px] font-bold uppercase tracking-wider"
              >
                2FA ACTIVE
              </span>
            </div>

            <div class="text-xs font-mono text-slate-400 flex items-center gap-2">
              <svg
                class="w-3.5 h-3.5 text-slate-500"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2"
                  d="M16 12a4 4 0 10-8 0 4 4 0 008 0zm0 0v1.5a2.5 2.5 0 005 0V12a9 9 0 10-9 9m4.5-1.206a8.959 8.959 0 01-4.5 1.207"
                />
              </svg>
              <span>{{ userStore.email }}</span>
            </div>

            <div class="text-[11px] font-mono text-slate-500 flex items-center gap-2 pt-0.5">
              <span v-if="userStore.joinedAt">Membre inscrit le {{ userStore.joinedAt }}</span>
              <span v-if="userStore.joinedAt">•</span>
              <span class="text-emerald-400 font-semibold">Traefik Reverse-Proxy Connecté</span>
            </div>
          </div>
        </div>

        <!-- 3 Key Metric Cards -->
        <div class="grid grid-cols-3 gap-3 sm:gap-4 font-rajdhani">
          <!-- Metric 1: Total Score -->
          <div
            class="bg-[#0a1a2f]/80 border border-[#333f59] rounded-xl p-4 text-center sm:min-w-[120px] shadow"
          >
            <div class="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
              Score Total
            </div>
            <div class="text-2xl sm:text-3xl font-black text-[#ffcc00] font-mono mt-1">
              {{ userStore.score }}
            </div>
            <div class="text-[10px] text-slate-500 font-mono mt-0.5">points</div>
          </div>

          <!-- Metric 2: Rank -->
          <div
            class="bg-[#0a1a2f]/80 border border-[#333f59] rounded-xl p-4 text-center sm:min-w-[120px] shadow"
          >
            <div class="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
              Rang Global
            </div>
            <div class="text-2xl sm:text-3xl font-black text-[#7ec8ff] font-mono mt-1">
              #{{ userStore.rank ?? '—' }}
            </div>
            <div class="text-[10px] text-emerald-400 font-mono mt-0.5">Classement</div>
          </div>

          <!-- Metric 3: Completion Rate -->
          <div
            class="bg-[#0a1a2f]/80 border border-[#333f59] rounded-xl p-4 text-center sm:min-w-[120px] shadow"
          >
            <div class="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
              Complétion Web
            </div>
            <div class="text-2xl sm:text-3xl font-black text-white font-mono mt-1">
              {{ completionRate }}%
            </div>
            <div class="text-[10px] text-slate-400 font-mono mt-0.5">
              {{ solvedCount }} / {{ totalChallengesCount }} défis
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- ========================================== -->
    <!-- 2. PROGRESSION PAR CATÉGORIE WEB           -->
    <!-- ========================================== -->
    <section class="space-y-4">
      <div class="flex items-center justify-between">
        <div class="space-y-1">
          <div class="flex items-center gap-2">
            <span class="w-2 h-2 bg-[#ff3e3e]"></span>
            <h2 class="text-xs font-bold text-[#ff3e3e] uppercase tracking-wider font-rajdhani">
              Matrice de Compétences
            </h2>
          </div>
          <h3 class="text-xl sm:text-2xl font-black text-white font-inter tracking-tight">
            Progression par Domaine Web HTTPS
          </h3>
        </div>
        <span
          class="text-xs font-mono text-slate-400 bg-[#162545] px-3 py-1 rounded border border-[#333f59]"
        >
          Périmètre V1 Traefik
        </span>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div
          v-for="cat in categoriesProgress"
          :key="cat.name"
          class="bg-[#162545]/40 border border-[#333f59] rounded-xl p-5 backdrop-blur-sm space-y-3"
        >
          <div class="flex items-center justify-between">
            <div class="flex items-center gap-2.5">
              <div
                class="w-7 h-7 rounded bg-[#0a1a2f] border border-[#333f59] flex items-center justify-center text-[#7ec8ff]"
              >
                <svg
                  v-if="cat.icon === 'terminal'"
                  class="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M8 9l3 3-3 3m5 0h3M5 20h14a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"
                  />
                </svg>
                <svg
                  v-else-if="cat.icon === 'browser'"
                  class="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M9.75 17L9 20l-1 1h8l-1-1-.75-3M3 13h18M5 17h14a2 2 0 002-2V5a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
                  />
                </svg>
                <svg
                  v-else-if="cat.icon === 'key'"
                  class="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z"
                  />
                </svg>
                <svg
                  v-else-if="cat.icon === 'server'"
                  class="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M5 12h14M5 12a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2M5 12a2 2 0 00-2 2v4a2 2 0 002 2h14a2 2 0 002-2v-4a2 2 0 00-2-2m-2-4h.01M17 16h.01"
                  />
                </svg>
                <svg v-else class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                  />
                </svg>
              </div>
              <span class="text-sm font-bold text-white font-rajdhani">{{ cat.name }}</span>
            </div>

            <div class="text-xs font-mono font-bold text-slate-300">
              <span class="text-[#7ec8ff]">{{ cat.solved }}</span> / {{ cat.total }}
              <span class="text-slate-500 font-normal ml-1">({{ cat.percent }}%)</span>
            </div>
          </div>

          <!-- Progress Bar Container -->
          <div
            class="w-full h-2 rounded-full bg-[#0a1a2f] border border-[#333f59]/80 overflow-hidden"
          >
            <div
              class="h-full bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] transition-all duration-700 ease-out rounded-full"
              :style="{ width: `${cat.percent}%` }"
            ></div>
          </div>
        </div>
      </div>
    </section>

    <!-- ========================================== -->
    <!-- 3. HISTORIQUE DES FLAGS & SÉCURITÉ / INSTANCES -->
    <!-- ========================================== -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
      <!-- Left Column (8 cols): Solved Flags History -->
      <div class="lg:col-span-8 space-y-4">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2">
            <span class="w-2 h-2 bg-[#7ec8ff]"></span>
            <h3 class="text-lg font-black text-white font-inter tracking-tight">
              Historique des Flags Validés
            </h3>
          </div>
          <span class="text-xs font-mono text-emerald-400 font-bold">
            {{ solvedCount }} défis validés
          </span>
        </div>

        <div
          class="relative bg-[#162545]/40 border border-[#333f59] rounded-xl backdrop-blur-sm"
        >
          <!-- Tech Brackets Accents -->
          <span
            class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-xl pointer-events-none z-10"
          ></span>
          <span
            class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-xl pointer-events-none z-10"
          ></span>
          <span
            class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-xl pointer-events-none z-10"
          ></span>
          <span
            class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-xl pointer-events-none z-10"
          ></span>

          <div class="overflow-x-auto rounded-xl overflow-hidden">
            <table class="w-full text-left font-rajdhani border-collapse">
              <thead>
                <tr
                  class="border-b border-[#333f59] text-xs font-bold uppercase tracking-wider text-slate-400 bg-[#0a1a2f]/40"
                >
                  <th class="py-3 px-4">Défi Web Résolu</th>
                  <th class="py-3 px-4 hidden sm:table-cell">Catégorie</th>
                  <th class="py-3 px-4 text-center">Points</th>
                  <th class="py-3 px-4 text-right">Horodatage</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-[#333f59]/40 text-sm">
                <tr
                  v-for="flag in userStore.solvedChallenges"
                  :key="flag.id"
                  class="hover:bg-[#162545]/80 transition-colors"
                >
                  <!-- Title & Success Icon -->
                  <td class="py-3.5 px-4 font-bold text-white">
                    <div class="flex items-center gap-2">
                      <svg
                        class="w-4 h-4 text-emerald-400 shrink-0"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                      >
                        <path
                          stroke-linecap="round"
                          stroke-linejoin="round"
                          stroke-width="2.5"
                          d="M5 13l4 4L19 7"
                        />
                      </svg>
                      <span class="font-mono text-xs sm:text-sm">{{ flag.title }}</span>
                    </div>
                  </td>

                  <!-- Category Badge -->
                  <td class="py-3.5 px-4 hidden sm:table-cell">
                    <span
                      class="px-2 py-0.5 rounded border text-[11px] font-mono"
                      :class="flag.badgeColor"
                    >
                      {{ flag.category }}
                    </span>
                  </td>

                  <!-- Points -->
                  <td class="py-3.5 px-4 text-center font-mono font-bold text-[#ffcc00]">
                    +{{ flag.points }} pts
                  </td>

                  <!-- Timestamp -->
                  <td class="py-3.5 px-4 text-right font-mono text-xs text-slate-400">
                    {{ flag.solvedAt }}
                  </td>
                </tr>

                <tr v-if="userStore.solvedChallenges.length === 0">
                  <td colspan="4" class="py-8 text-center text-slate-500 font-mono text-xs">
                    Aucun flag validé pour le moment. Explorez le catalogue de défis pour débuter.
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <!-- Right Column (4 cols): 2FA Security & Active Instances -->
      <div class="lg:col-span-4 space-y-6">
        <!-- ========================================== -->
        <!-- SÉCURITÉ 2FA (TOTP)                        -->
        <!-- ========================================== -->
        <div
          id="totp-security-card"
          class="relative bg-[#162545]/50 border border-[#333f59] rounded-xl p-6 backdrop-blur-sm space-y-4"
        >
          <span
            class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-xl pointer-events-none"
          ></span>
          <span
            class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-xl pointer-events-none"
          ></span>
          <span
            class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-xl pointer-events-none"
          ></span>
          <span
            class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-xl pointer-events-none"
          ></span>

          <div class="flex items-center justify-between border-b border-[#333f59]/60 pb-3">
            <h3
              class="text-sm font-bold text-white uppercase tracking-wider font-rajdhani flex items-center gap-2"
            >
              <span
                class="w-2 h-2"
                :class="userStore.totpEnabled ? 'bg-emerald-400' : 'bg-[#ff3e3e]'"
              ></span>
              Sécurité 2FA (TOTP)
            </h3>
            <span
              :class="[
                userStore.totpEnabled
                  ? 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
                  : 'text-amber-300 bg-amber-500/10 border-amber-500/30',
                'text-[10px] font-mono font-bold px-2 py-0.5 rounded border uppercase',
              ]"
            >
              {{ userStore.totpEnabled ? 'Activée' : 'Désactivée' }}
            </span>
          </div>

          <!-- Feedback messages -->
          <div
            v-if="twoFactorSuccess"
            class="p-2.5 rounded bg-emerald-500/10 border border-emerald-500/40 text-emerald-300 text-xs font-mono"
          >
            {{ twoFactorSuccess }}
          </div>
          <div
            v-if="twoFactorError"
            class="p-2.5 rounded bg-[#ff3e3e]/10 border border-[#ff3e3e]/50 text-[#ff3e3e] text-xs font-mono"
          >
            {{ twoFactorError }}
          </div>

          <!-- ÉTAT 1 : 2FA NON ACTIVÉE -->
          <template v-if="!userStore.totpEnabled">
            <p class="text-[11px] text-slate-300 leading-relaxed font-inter">
              Protégez votre compte avec une application TOTP (Google Authenticator, 2FAS, FreeOTP).
            </p>

            <!-- Bouton initial pour générer le QR code -->
            <button
              v-if="!setupData"
              type="button"
              :disabled="twoFactorLoading"
              class="w-full bg-[#004e7a] hover:bg-[#004e7a]/80 text-white border border-[#7ec8ff]/60 hover:border-[#7ec8ff] font-rajdhani font-bold py-2.5 rounded-lg text-xs tracking-wider uppercase transition-all shadow cursor-pointer disabled:opacity-60"
              @click="startTwoFactorSetup"
            >
              {{ twoFactorLoading ? 'Génération du QR Code...' : 'Activer la 2FA (QR Code)' }}
            </button>

            <!-- Étape de scan QR Code + validation du 1er code -->
            <div v-else class="space-y-4 pt-1">
              <div
                class="bg-white p-3 rounded-lg w-44 h-44 mx-auto flex items-center justify-center shadow-inner"
              >
                <img
                  :src="setupData.qr_code"
                  alt="QR Code TOTP"
                  class="w-full h-full object-contain"
                />
              </div>

              <!-- Clé manuelle -->
              <div class="space-y-1">
                <div class="text-[10px] font-mono uppercase text-slate-400">
                  Clé manuelle (si scan impossible) :
                </div>
                <div
                  class="flex items-center justify-between gap-2 bg-[#0a1a2f] border border-[#333f59] rounded px-2.5 py-1.5 font-mono text-[11px] text-[#7ec8ff]"
                >
                  <span class="truncate select-all">{{ setupData.secret }}</span>
                  <button
                    type="button"
                    class="text-[10px] uppercase text-slate-300 hover:text-white shrink-0 cursor-pointer"
                    @click="copySecret"
                  >
                    {{ secretCopied ? 'Copié ✓' : 'Copier' }}
                  </button>
                </div>
              </div>

              <!-- Saisie du 1er code à 6 chiffres -->
              <form class="space-y-2.5" @submit.prevent="confirmEnableTwoFactor">
                <label class="block text-[10px] font-mono uppercase text-slate-300">
                  Code à 6 chiffres de vérification :
                </label>
                <div class="flex gap-2">
                  <input
                    v-model="enableCode"
                    type="text"
                    inputmode="numeric"
                    maxlength="6"
                    placeholder="123456"
                    class="flex-1 bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded px-3 py-2 text-center font-mono text-sm font-bold tracking-widest focus:outline-none"
                  />
                  <button
                    type="submit"
                    :disabled="twoFactorLoading"
                    class="bg-emerald-600 hover:bg-emerald-500 text-white font-rajdhani font-bold px-4 py-2 rounded text-xs uppercase tracking-wider cursor-pointer disabled:opacity-60"
                  >
                    Activer
                  </button>
                </div>
              </form>
            </div>
          </template>

          <!-- ÉTAT 2 : 2FA ACTIVÉE -->
          <template v-else>
            <p class="text-[11px] text-slate-300 leading-relaxed font-inter">
              Votre compte est protégé par un code à usage unique de 30 secondes à chaque connexion.
            </p>

            <div
              v-if="userStore.isAdmin"
              class="text-[11px] font-mono text-[#7ec8ff] bg-[#0a1a2f]/80 border border-[#333f59] rounded p-2.5"
            >
              Protection obligatoire pour les comptes administrateurs.
            </div>

            <template v-else>
              <button
                v-if="!showDisableForm"
                type="button"
                class="w-full border border-[#ff3e3e]/70 hover:bg-[#ff3e3e]/15 text-[#ff3e3e] font-rajdhani font-bold py-2 rounded-lg text-xs uppercase tracking-wider transition-colors cursor-pointer"
                @click="openDisableForm"
              >
                Désactiver la 2FA
              </button>

              <form v-else class="space-y-3 pt-1" @submit.prevent="submitDisableTwoFactor">
                <div class="space-y-1">
                  <label class="block text-[10px] font-mono uppercase text-slate-300">
                    Mot de passe actuel (requis)
                  </label>
                  <input
                    v-model="disablePassword"
                    type="password"
                    required
                    placeholder="••••••••••••"
                    class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white rounded px-3 py-2 text-xs font-mono focus:outline-none"
                  />
                </div>
                <div class="space-y-1">
                  <label class="block text-[10px] font-mono uppercase text-slate-300">
                    Code TOTP actuel (optionnel)
                  </label>
                  <input
                    v-model="disableCode"
                    type="text"
                    inputmode="numeric"
                    maxlength="6"
                    placeholder="123456"
                    class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white rounded px-3 py-2 text-xs font-mono tracking-widest focus:outline-none"
                  />
                </div>
                <div class="flex gap-2">
                  <button
                    type="submit"
                    :disabled="twoFactorLoading"
                    class="flex-1 bg-[#ff3e3e] hover:bg-[#ff3e3e]/90 text-white font-rajdhani font-bold py-2 rounded text-xs uppercase tracking-wider cursor-pointer disabled:opacity-60"
                  >
                    Confirmer
                  </button>
                  <button
                    type="button"
                    class="px-3 py-2 rounded border border-[#333f59] text-slate-300 hover:text-white font-rajdhani font-bold text-xs uppercase cursor-pointer"
                    @click="cancelDisableForm"
                  >
                    Annuler
                  </button>
                </div>
              </form>
            </template>
          </template>
        </div>

        <!-- Active Instances Box -->
        <div
          class="relative bg-[#162545]/50 border border-[#333f59] rounded-xl p-6 backdrop-blur-sm space-y-5"
        >
          <!-- Tech Brackets Accents -->
          <span
            class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-xl pointer-events-none"
          ></span>
          <span
            class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-xl pointer-events-none"
          ></span>
          <span
            class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-xl pointer-events-none"
          ></span>
          <span
            class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-xl pointer-events-none"
          ></span>

          <div class="flex items-center justify-between border-b border-[#333f59]/60 pb-3">
            <h3
              class="text-sm font-bold text-white uppercase tracking-wider font-rajdhani flex items-center gap-2"
            >
              <span class="w-2 h-2 bg-[#7ec8ff]"></span>
              Mes Instances Actives
            </h3>
            <span
              class="text-[10px] font-mono text-emerald-400 font-bold bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/30"
            >
              DOCKER SWARM
            </span>
          </div>

          <!-- Quota Indicator -->
          <div class="space-y-2">
            <div class="flex items-center justify-between text-xs font-mono">
              <span class="text-slate-400">QUOTA MAXIMAL</span>
              <span class="text-[#7ec8ff] font-bold">2 instances / joueur</span>
            </div>
          </div>

          <!-- Active Instance Summary Card (Demo only) -->
          <div
            v-if="IS_DEMO_MODE"
            class="bg-[#0a1a2f]/80 border border-[#333f59] rounded-lg p-3 space-y-2 text-xs font-mono"
          >
            <div class="flex items-center justify-between text-[11px]">
              <span class="text-white font-bold truncate">SQL Injection — Blind</span>
              <span class="text-emerald-400 font-bold flex items-center gap-1 shrink-0">
                <span class="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                EN LIGNE
              </span>
            </div>
            <div class="text-[10px] text-[#7ec8ff] truncate">
              https://a9f3b8c1.chal.ctf.upjv.local
            </div>
          </div>

          <p class="text-[11px] text-slate-400 font-inter leading-relaxed">
            Chaque conteneur dispose d'un sous-domaine chiffré HTTPS Traefik et d'une durée de vie
            de 60 min (extensible jusqu'à 3h).
          </p>

          <!-- Direct Link to Challenges -->
          <RouterLink
            to="/challenges"
            class="w-full bg-[#004e7a] hover:bg-[#004e7a]/80 text-white border border-[#7ec8ff]/60 hover:border-[#7ec8ff] font-rajdhani font-bold py-2.5 rounded-lg text-xs tracking-wider uppercase transition-all shadow flex items-center justify-center gap-2"
          >
            <span>Gérer mes conteneurs</span>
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
                d="M14 5l7 7m0 0l-7 7m7-7H3"
              />
            </svg>
          </RouterLink>
        </div>

        <!-- Security & Audit Info Card -->
        <div
          class="bg-[#162545]/30 border border-[#333f59] rounded-xl p-5 space-y-3 font-mono text-xs"
        >
          <div
            class="flex items-center gap-2 text-slate-300 font-bold text-xs uppercase font-rajdhani"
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
                stroke-width="2"
                d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
              />
            </svg>
            <span>Intégrité de Session</span>
          </div>
          <div class="text-[11px] text-slate-400 leading-relaxed font-inter">
            Authentification via jeton Bearer JWT signé HMAC-SHA256 et protection TOTP RFC 6238. Vos
            soumissions de flags sont horodatées et vérifiées par le backend FastAPI.
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
