<script setup>
import { ref, computed, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useUserStore } from '../stores/userStore'
import authService from '../services/authService'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

const activeTab = ref(route.query.tab === 'register' ? 'register' : 'login') // 'login' | 'register'

watch(
  () => route.query.tab,
  (tab) => {
    if (tab === 'register' || tab === 'login') {
      if (activeTab.value !== tab) {
        switchTab(tab)
      }
    }
  },
)
const email = ref('')
const password = ref('')
const confirmPassword = ref('')
const usernameInput = ref('')
const totpCode = ref('')
const showPassword = ref(false)
const errorMessage = ref('')
const successMessage = ref('')

// Forgot password (TOTP self-service reset)
const isForgotPasswordMode = ref(false)
const resetTotpCode = ref('')
const resetNewPassword = ref('')
const resetConfirmPassword = ref('')
const isResettingPassword = ref(false)

const isTwoFactorStep = computed(() => Boolean(userStore.pending2FAToken))

const switchTab = (tab) => {
  activeTab.value = tab
  isForgotPasswordMode.value = false
  errorMessage.value = ''
  successMessage.value = ''
  confirmPassword.value = ''
  totpCode.value = ''
  userStore.clearPending2FA()
}

const openForgotPassword = () => {
  isForgotPasswordMode.value = true
  errorMessage.value = ''
  successMessage.value = ''
  resetTotpCode.value = ''
  resetNewPassword.value = ''
  resetConfirmPassword.value = ''
  userStore.clearPending2FA()
}

const closeForgotPassword = () => {
  isForgotPasswordMode.value = false
  errorMessage.value = ''
  resetTotpCode.value = ''
  resetNewPassword.value = ''
  resetConfirmPassword.value = ''
}

const cancelTwoFactor = () => {
  userStore.clearPending2FA()
  totpCode.value = ''
  errorMessage.value = ''
}

function redirectAfterSuccess() {
  if (userStore.totpSetupRequired) {
    router.push('/profile')
    return
  }
  const rawRedirect = typeof route.query.redirect === 'string' ? route.query.redirect : ''
  const safeRedirect =
    rawRedirect.startsWith('/') && !rawRedirect.startsWith('//') ? rawRedirect : '/challenges'
  router.push(safeRedirect)
}

function extractApiErrorMessage(err) {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join(' • ')
  }
  if (err?.response?.data?.message) {
    return err.response.data.message
  }
  if (err?.response?.status === 429) {
    return 'Trop de tentatives échouées (5 max). Veuillez recommencer la connexion.'
  }
  if (err?.response?.status === 401) {
    return isTwoFactorStep.value
      ? 'Code TOTP invalide ou session temporaire expirée.'
      : 'Email ou mot de passe incorrect.'
  }
  if (err?.response?.status === 422) {
    return 'Données du formulaire invalides. Vérifiez les champs saisis.'
  }
  if (!err?.response) {
    return "Impossible de joindre le serveur d'authentification."
  }
  return "Erreur lors de la tentative d'authentification."
}

const handleAuth = async () => {
  errorMessage.value = ''
  successMessage.value = ''

  if (!email.value.trim()) {
    errorMessage.value = 'Veuillez saisir votre adresse email.'
    return
  }
  if (!password.value) {
    errorMessage.value = 'Veuillez renseigner votre mot de passe.'
    return
  }

  try {
    if (activeTab.value === 'register') {
      if (!usernameInput.value.trim()) {
        errorMessage.value = 'Veuillez choisir un pseudo.'
        return
      }
      if (password.value !== confirmPassword.value) {
        errorMessage.value = 'Les mots de passe ne correspondent pas.'
        return
      }
      await userStore.register({
        email: email.value.trim(),
        password: password.value,
        username: usernameInput.value.trim(),
      })
      if (!userStore.isAuthenticated) {
        const loginRes = await userStore.login({
          email: email.value.trim(),
          password: password.value,
        })
        if (loginRes?.requires_2fa) {
          totpCode.value = ''
          return
        }
      }
    } else {
      const loginRes = await userStore.login({
        email: email.value.trim(),
        password: password.value,
      })
      if (loginRes?.requires_2fa) {
        totpCode.value = ''
        return
      }
    }

    redirectAfterSuccess()
  } catch (err) {
    errorMessage.value = extractApiErrorMessage(err)
  }
}

const handleVerify2FA = async () => {
  errorMessage.value = ''
  const cleanCode = totpCode.value.replace(/\s+/g, '')

  if (!/^\d{6}$/.test(cleanCode)) {
    errorMessage.value = 'Veuillez saisir un code TOTP valide à 6 chiffres.'
    return
  }

  try {
    await userStore.verifyTwoFactor(cleanCode)
    totpCode.value = ''
    redirectAfterSuccess()
  } catch (err) {
    errorMessage.value = extractApiErrorMessage(err)
    // Après 5 échecs (HTTP 429) ou token expiré, il faut recommencer la connexion
    if (err?.response?.status === 429) {
      userStore.clearPending2FA()
      totpCode.value = ''
    }
  }
}

const handlePasswordReset = async () => {
  errorMessage.value = ''
  successMessage.value = ''

  if (!email.value.trim()) {
    errorMessage.value = 'Veuillez saisir votre adresse email.'
    return
  }

  const cleanCode = resetTotpCode.value.replace(/\s+/g, '')
  if (!/^\d{6}$/.test(cleanCode)) {
    errorMessage.value = 'Veuillez saisir un code TOTP valide à 6 chiffres.'
    return
  }

  if (!resetNewPassword.value || resetNewPassword.value.length < 8) {
    errorMessage.value = 'Le nouveau mot de passe doit contenir au moins 8 caractères.'
    return
  }

  if (resetNewPassword.value !== resetConfirmPassword.value) {
    errorMessage.value = 'Les deux nouveaux mots de passe ne correspondent pas.'
    return
  }

  isResettingPassword.value = true
  try {
    const res = await authService.resetPasswordWithTotp({
      email: email.value.trim(),
      code: cleanCode,
      newPassword: resetNewPassword.value,
      confirmPassword: resetConfirmPassword.value,
    })
    password.value = ''
    closeForgotPassword()
    activeTab.value = 'login'
    successMessage.value =
      res?.message || 'Mot de passe réinitialisé avec succès. Vous pouvez vous connecter.'
  } catch (err) {
    errorMessage.value = extractApiErrorMessage(err)
  } finally {
    isResettingPassword.value = false
  }
}
</script>

<template>
  <div class="min-h-[75vh] flex items-center justify-center py-8 px-4 font-inter">
    <div class="w-full max-w-md relative">
      <!-- Glow ambient background -->
      <div
        class="absolute -inset-1 bg-gradient-to-r from-[#004e7a] via-[#7ec8ff]/20 to-[#ff3e3e]/30 rounded-xl blur-lg opacity-40"
      ></div>

      <!-- Auth Card -->
      <div
        class="relative bg-[#162545]/90 border border-[#333f59] rounded-xl p-8 backdrop-blur-md shadow-2xl space-y-6"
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

        <!-- Card Header with Brand -->
        <div class="text-center space-y-3">
          <div
            class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#0a1a2f] border border-[#333f59] text-[10px] font-mono text-[#7ec8ff] uppercase tracking-widest"
          >
            <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            {{
              isTwoFactorStep
                ? 'VÉRIFICATION TOTP 2FA'
                : isForgotPasswordMode
                  ? 'RÉINITIALISATION MOT DE PASSE'
                  : 'PORTAIL AUTHENTIFICATION SECURE'
            }}
          </div>
          <div class="flex justify-center pt-1">
            <img
              src="/branding/kraken_logo_v3.svg"
              alt="Kraken"
              class="h-16 sm:h-20 w-auto object-contain"
            />
          </div>
          <p class="text-xs text-slate-400 font-mono">
            {{
              isTwoFactorStep
                ? 'Saisissez le code à 6 chiffres généré par votre application'
                : isForgotPasswordMode
                  ? 'Réinitialisation autonome via votre application 2FA TOTP'
                  : 'Accès réservé aux auditeurs et étudiants'
            }}
          </p>
        </div>

        <!-- Mode Toggle Tabs (Login / Register - hidden during 2FA & Forgot Password steps) -->
        <div
          v-if="!isTwoFactorStep && !isForgotPasswordMode"
          class="grid grid-cols-2 p-1 bg-[#0a1a2f] border border-[#333f59] rounded-lg font-rajdhani text-xs font-bold uppercase tracking-wider"
        >
          <button
            type="button"
            :class="[
              activeTab === 'login'
                ? 'bg-[#004e7a] text-white shadow'
                : 'text-slate-400 hover:text-white',
              'py-2 rounded transition-all cursor-pointer',
            ]"
            @click="switchTab('login')"
          >
            Connexion
          </button>
          <button
            type="button"
            :class="[
              activeTab === 'register'
                ? 'bg-[#004e7a] text-white shadow'
                : 'text-slate-400 hover:text-white',
              'py-2 rounded transition-all cursor-pointer',
            ]"
            @click="switchTab('register')"
          >
            S'inscrire
          </button>
        </div>

        <!-- Success Feedback Message -->
        <div
          v-if="successMessage"
          class="p-3 bg-emerald-500/10 border border-emerald-500/50 rounded text-xs font-mono text-emerald-300 flex items-center gap-2"
        >
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
          <span>{{ successMessage }}</span>
        </div>

        <!-- Error Feedback Message -->
        <div
          v-if="errorMessage"
          class="p-3 bg-[#ff3e3e]/10 border border-[#ff3e3e]/50 rounded text-xs font-mono text-[#ff3e3e] flex items-center gap-2"
        >
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
          <span>{{ errorMessage }}</span>
        </div>

        <!-- ========================================== -->
        <!-- STEP 2: TOTP 6-DIGIT CODE VERIFICATION     -->
        <!-- ========================================== -->
        <form v-if="isTwoFactorStep" class="space-y-5" @submit.prevent="handleVerify2FA">
          <div
            class="bg-[#0a1a2f]/80 border border-[#333f59] rounded-lg p-3.5 text-center space-y-1"
          >
            <div class="text-[11px] font-mono text-slate-400">
              Compte :
              <span class="text-[#7ec8ff] font-bold">{{ userStore.pending2FAEmail || email }}</span>
            </div>
            <div class="text-[10px] font-mono text-slate-500">
              Google Authenticator / 2FAS • Validité 30s
            </div>
          </div>

          <div class="space-y-2">
            <label
              for="totp-login-code"
              class="block text-xs font-mono uppercase text-slate-300 tracking-wider text-center"
            >
              Code de vérification (6 chiffres)
            </label>
            <input
              id="totp-login-code"
              v-model="totpCode"
              type="text"
              inputmode="numeric"
              autocomplete="one-time-code"
              maxlength="6"
              autofocus
              placeholder="000000"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg px-4 py-3 text-center text-2xl font-mono font-bold tracking-[0.45em] focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
          </div>

          <button
            type="submit"
            :disabled="userStore.isLoading"
            class="w-full bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] hover:from-[#004e7a]/90 hover:to-[#7ec8ff]/90 text-white font-rajdhani font-bold py-3 rounded-lg text-sm uppercase tracking-wider shadow-lg shadow-[#004e7a]/40 transition-all duration-200 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed"
          >
            <svg
              v-if="userStore.isLoading"
              class="animate-spin h-5 w-5 text-white"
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
            <span>{{ userStore.isLoading ? 'Vérification...' : 'Valider le code 2FA' }}</span>
          </button>

          <button
            type="button"
            class="w-full text-xs font-mono text-slate-400 hover:text-white transition-colors py-1 cursor-pointer"
            @click="cancelTwoFactor"
          >
            ← Retour à la connexion
          </button>
        </form>

        <!-- ========================================== -->
        <!-- FORGOT PASSWORD: TOTP SELF-SERVICE RESET   -->
        <!-- ========================================== -->
        <form
          v-else-if="isForgotPasswordMode"
          class="space-y-4"
          @submit.prevent="handlePasswordReset"
        >
          <!-- Email Field -->
          <div class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Adresse Email du compte
            </label>
            <input
              v-model="email"
              type="email"
              required
              placeholder="pseudo@ctf-upjv.test"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg px-3.5 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
          </div>

          <!-- TOTP 6-digit code -->
          <div class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Code 2FA TOTP (6 chiffres)
            </label>
            <input
              v-model="resetTotpCode"
              type="text"
              inputmode="numeric"
              autocomplete="one-time-code"
              maxlength="6"
              required
              placeholder="000000"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg px-4 py-2.5 text-center text-lg font-mono font-bold tracking-[0.4em] focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
          </div>

          <!-- New Password -->
          <div class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Nouveau Mot de Passe (8 car. min)
            </label>
            <input
              v-model="resetNewPassword"
              :type="showPassword ? 'text' : 'password'"
              minlength="8"
              required
              placeholder="••••••••••••"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg px-3.5 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
          </div>

          <!-- Confirm New Password -->
          <div class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Confirmer le Nouveau Mot de Passe
            </label>
            <input
              v-model="resetConfirmPassword"
              :type="showPassword ? 'text' : 'password'"
              minlength="8"
              required
              placeholder="••••••••••••"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg px-3.5 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
          </div>

          <button
            type="submit"
            :disabled="isResettingPassword"
            class="w-full bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] hover:from-[#004e7a]/90 hover:to-[#7ec8ff]/90 text-white font-rajdhani font-bold py-3 rounded-lg text-sm uppercase tracking-wider shadow-lg shadow-[#004e7a]/40 transition-all duration-200 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed"
          >
            <span>
              {{ isResettingPassword ? 'Réinitialisation...' : 'Réinitialiser le mot de passe' }}
            </span>
          </button>

          <!-- Help note for accounts without 2FA -->
          <div
            class="p-3 bg-[#0a1a2f]/80 border border-[#333f59] rounded-lg text-[11px] font-mono text-slate-400 leading-relaxed"
          >
            <span class="text-[#7ec8ff] font-bold">Pas de 2FA activée ?</span>
            Kraken est 100 % auto-hébergé sans serveur mail externe : demandez à un administrateur ou
            enseignant de réinitialiser votre accès.
          </div>

          <button
            type="button"
            class="w-full text-xs font-mono text-slate-400 hover:text-white transition-colors py-1 cursor-pointer"
            @click="closeForgotPassword"
          >
            ← Retour à la connexion
          </button>
        </form>

        <!-- ========================================== -->
        <!-- STEP 1: EMAIL & PASSWORD FORM              -->
        <!-- ========================================== -->
        <form v-else class="space-y-4" @submit.prevent="handleAuth">
          <!-- Username (only for register) -->
          <div v-if="activeTab === 'register'" class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Pseudo / Handle
            </label>
            <div class="relative">
              <span
                class="absolute inset-y-0 left-0 pl-3 flex items-center text-slate-500 font-mono text-sm"
              >
                &gt;
              </span>
              <input
                v-model="usernameInput"
                type="text"
                placeholder="ex: 0xHacker"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg pl-8 pr-4 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
            </div>
          </div>

          <!-- Email Field -->
          <div class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Adresse Email
            </label>
            <div class="relative">
              <span class="absolute inset-y-0 left-0 pl-3 flex items-center text-slate-500">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M16 12a4 4 0 10-8 0 4 4 0 008 0zm0 0v1.5a2.5 2.5 0 005 0V12a9 9 0 10-9 9m4.5-1.206a8.959 8.959 0 01-4.5 1.207"
                  />
                </svg>
              </span>
              <input
                v-model="email"
                type="email"
                required
                placeholder="pseudo@ctf-upjv.test"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg pl-9 pr-4 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
            </div>
          </div>

          <!-- Password Field -->
          <div class="space-y-1.5">
            <div class="flex items-center justify-between">
              <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
                Mot de Passe
              </label>
              <button
                v-if="activeTab === 'login'"
                type="button"
                class="text-[11px] font-mono text-[#7ec8ff] hover:underline cursor-pointer"
                @click="openForgotPassword"
              >
                Oublié ?
              </button>
            </div>
            <div class="relative">
              <span class="absolute inset-y-0 left-0 pl-3 flex items-center text-slate-500">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                  />
                </svg>
              </span>
              <input
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                required
                placeholder="••••••••••••"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg pl-9 pr-10 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
              <button
                type="button"
                class="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-500 hover:text-slate-300"
                @click="showPassword = !showPassword"
              >
                <svg
                  v-if="!showPassword"
                  class="w-4 h-4"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"
                  />
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"
                  />
                </svg>
                <svg v-else class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l18 18"
                  />
                </svg>
              </button>
            </div>
          </div>

          <!-- Confirm Password Field (only for register) -->
          <div v-if="activeTab === 'register'" class="space-y-1.5">
            <label class="block text-xs font-mono uppercase text-slate-300 tracking-wider">
              Confirmer le Mot de Passe
            </label>
            <div class="relative">
              <span class="absolute inset-y-0 left-0 pl-3 flex items-center text-slate-500">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
                  />
                </svg>
              </span>
              <input
                v-model="confirmPassword"
                :type="showPassword ? 'text' : 'password'"
                required
                placeholder="••••••••••••"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-600 rounded-lg pl-9 pr-4 py-2.5 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
            </div>
          </div>

          <!-- Submit Button with animated loader -->
          <button
            type="submit"
            :disabled="userStore.isLoading"
            class="w-full mt-4 bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] hover:from-[#004e7a]/90 hover:to-[#7ec8ff]/90 text-white font-rajdhani font-bold py-3 rounded-lg text-sm uppercase tracking-wider shadow-lg shadow-[#004e7a]/40 transition-all duration-200 flex items-center justify-center gap-2 cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed"
          >
            <!-- Spinner -->
            <svg
              v-if="userStore.isLoading"
              class="animate-spin h-5 w-5 text-white"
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

            <span>
              {{
                userStore.isLoading
                  ? 'Authentification en cours...'
                  : activeTab === 'login'
                    ? 'Initialiser la Session'
                    : 'Créer un Compte'
              }}
            </span>
          </button>
        </form>

        <!-- Security Disclaimer -->
        <div class="border-t border-[#333f59]/60 pt-4 text-center">
          <p class="text-[10px] font-mono text-slate-500">
            Connexion chiffrée SSL/TLS • Kraken Platform 2026
          </p>
        </div>
      </div>
    </div>
  </div>
</template>
