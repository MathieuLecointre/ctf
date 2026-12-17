<script setup>
import { ref, computed, onMounted } from 'vue'
import { sharedChallenges, OFFICIAL_CATEGORIES, POINTS_BY_DIFFICULTY } from '../data/mockChallenges'
import challengeService from '../services/challengeService'
import { useNotificationStore } from '../stores/notificationStore'
import { IS_DEMO_MODE } from '../config/env'

const notifStore = useNotificationStore()

// State: Real API list in production, shared mock list only in Demo Mode
const challengesList = IS_DEMO_MODE ? sharedChallenges : ref([])
const searchQuery = ref('')
const selectedCategory = ref('ALL')

onMounted(async () => {
  if (!IS_DEMO_MODE) {
    try {
      challengesList.value = await challengeService.getChallenges()
    } catch (err) {
      challengesList.value = []
    }
  }
})

// Modal & Form State
const isModalOpen = ref(false)
const isEditMode = ref(false)
const isSubmitting = ref(false)

const formErrors = ref({})

const defaultFormData = {
  id: '',
  title: '',
  category: 'Web',
  subcategory: 'Injection',
  categoryCode: 'WEB',
  type_acces: 'web',
  fichier_url: '',
  points: 100,
  difficulty: 2,
  timeoutMinutes: 60,
  isActive: true,
  description: '',
  flag: 'CTF{votre_flag_ici}',
  dockerImage: 'ctf/web-app:1.0',
  author: 'Admin'
}

const formData = ref({ ...defaultFormData })

const categories = OFFICIAL_CATEGORIES
const accessTypes = [
  { label: 'Web (Conteneur HTTPS Traefik)', value: 'web' },
  { label: 'Fichier (Téléchargement sans conteneur)', value: 'fichier' },
  { label: 'VPN (Réseau / Système V2)', value: 'vpn' }
]
const webSubcategories = ['Injection', 'Client-Side', 'API & Auth', 'Server-Side', 'Asymétrique', 'Réseau / PCAP']

// Docker Whitelist Regex: strictly requires starting with 'ctf/'
const DOCKER_IMAGE_REGEX = /^ctf\/[a-z0-9\-_]+(:[a-z0-9.\-_]+)?$/
const FLAG_REGEX = /^CTF\{[A-Za-z0-9_\-!@#$%^&*+=?]+\}$/

// Active count for header display
const activeCount = computed(() => challengesList.value.filter((c) => c.isActive !== false).length)

// Filtered Challenges List
const filteredChallenges = computed(() => {
  return challengesList.value.filter((chal) => {
    const matchesSearch =
      chal.title.toLowerCase().includes(searchQuery.value.toLowerCase()) ||
      chal.dockerImage?.toLowerCase().includes(searchQuery.value.toLowerCase())
    const matchesCat = selectedCategory.value === 'ALL' || chal.category === selectedCategory.value
    return matchesSearch && matchesCat
  })
})

// Sync official points scale when difficulty changes
const onDifficultyChange = () => {
  formData.value.points = POINTS_BY_DIFFICULTY[formData.value.difficulty] || 100
}

// Open Modal for Create
const openCreateModal = () => {
  isEditMode.value = false
  formData.value = {
    ...defaultFormData,
    id: `chal-${Date.now().toString(36)}`,
    flag: `CTF{web_flag_${Math.random().toString(36).substring(2, 8)}}`,
    dockerImage: 'ctf/web-new-service:1.0'
  }
  formErrors.value = {}
  isModalOpen.value = true
}

// Open Modal for Edit
const openEditModal = (chal) => {
  isEditMode.value = true
  formData.value = {
    id: chal.id,
    title: chal.title,
    category: chal.category,
    subcategory: chal.subcategory || 'Injection',
    categoryCode: chal.categoryCode || 'WEB',
    type_acces: chal.type_acces || 'web',
    fichier_url: chal.fichier_url || '',
    points: chal.points,
    difficulty: chal.difficulty,
    timeoutMinutes: chal.timeoutMinutes || 60,
    isActive: chal.isActive !== false,
    description: chal.description,
    flag: chal.flag || 'CTF{flag_placeholder}',
    dockerImage: chal.dockerImage || (chal.type_acces === 'web' ? `ctf/${chal.id}:1.0` : ''),
    author: chal.author || 'Admin'
  }
  formErrors.value = {}
  isModalOpen.value = true
}

// Validate Form
const validateForm = () => {
  const errors = {}

  if (!formData.value.title.trim()) {
    errors.title = 'Le titre du défi est obligatoire.'
  }

  if (!formData.value.description.trim()) {
    errors.description = 'La description technique est requise.'
  }

  if (!formData.value.points || formData.value.points < 50) {
    errors.points = 'Barème minimum : 50 points.'
  }

  // Flag format validation: CTF{...}
  if (!FLAG_REGEX.test(formData.value.flag.trim())) {
    errors.flag = 'Le flag doit respecter le format CTF{...} sans espaces.'
  }

  // Conditional validation by type_acces
  if (formData.value.type_acces === 'web') {
    const image = (formData.value.dockerImage || '').trim()
    if (!image) {
      errors.dockerImage = "L'image Docker est obligatoire pour un défi Web."
    } else if (!image.startsWith('ctf/')) {
      errors.dockerImage = "Règle de sécurité orchestrateur : l'image doit obligatoirement commencer par 'ctf/' (ex: ctf/web-sqli:1.0)."
    } else if (!DOCKER_IMAGE_REGEX.test(image)) {
      errors.dockerImage = 'Format d\'image Docker invalide (utilisez des minuscules, chiffres, tirets et un tag optionnel ex: ctf/web-app:1.0).'
    }
  } else if (formData.value.type_acces === 'fichier') {
    if (!(formData.value.fichier_url || '').trim()) {
      errors.fichier_url = "L'URL de téléchargement du fichier est obligatoire (ex: /downloads/archive.zip)."
    }
  }

  formErrors.value = errors
  return Object.keys(errors).length === 0
}

// Handle Form Submission
const handleSubmit = async () => {
  if (!validateForm()) return

  isSubmitting.value = true

  try {
    const isWeb = formData.value.type_acces === 'web'
    const isFile = formData.value.type_acces === 'fichier'
    const payload = {
      ...formData.value,
      dockerImage: isWeb ? formData.value.dockerImage.trim() : null,
      fichier_url: isFile ? formData.value.fichier_url.trim() : null,
      categoryCode: formData.value.category.toUpperCase().slice(0, 4),
      targetSubdomain: isWeb ? formData.value.title.toLowerCase().replace(/[^a-z0-9]/g, '-') : null,
      targetUrl: isWeb ? `https://${Math.random().toString(36).substring(2, 10)}.chal.ctf.upjv.local` : null,
      borderAccent: 'border-emerald-500/80',
      badgeColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30'
    }

    if (isEditMode.value) {
      // Update
      await challengeService.updateChallenge(payload.id, payload)
      const index = challengesList.value.findIndex((c) => c.id === payload.id)
      if (index !== -1) {
        challengesList.value[index] = { ...challengesList.value[index], ...payload }
      }
      notifStore.addNotification({
        id: Date.now(),
        title: 'DÉFI MODIFIÉ',
        category: 'FLAG_SOLVED',
        message: `Le défi "${payload.title}" a été mis à jour avec succès.`,
        timestamp: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
      })
    } else {
      // Create
      const created = await challengeService.createChallenge(payload)
      challengesList.value.unshift({ ...created, isActive: true })
      notifStore.addNotification({
        id: Date.now(),
        title: 'NOUVEAU DÉFI CRÉÉ',
        category: 'FLAG_SOLVED',
        message: `Le défi "${payload.title}" (${payload.dockerImage}) a été ajouté au catalogue.`,
        timestamp: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
      })
    }

    isModalOpen.value = false
  } catch (err) {
    notifStore.addNotification({
      id: Date.now(),
      title: 'ERREUR ADMIN',
      category: 'FIRST_BLOOD',
      message: 'Erreur lors de l\'enregistrement du défi.',
      timestamp: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
    })
  } finally {
    isSubmitting.value = false
  }
}

// Toggle Active/Inactive status (DB never deletes challenge history)
const toggleChallengeStatus = async (chal) => {
  const nextStatus = !(chal.isActive !== false)
  try {
    await challengeService.toggleChallengeStatus(chal.id, nextStatus)
    chal.isActive = nextStatus

    notifStore.addNotification({
      id: Date.now(),
      title: nextStatus ? 'DÉFI RÉACTIVÉ' : 'DÉFI DÉSACTIVÉ',
      category: nextStatus ? 'FLAG_SOLVED' : 'FIRST_BLOOD',
      message: nextStatus
        ? `Le défi "${chal.title}" est de nouveau visible dans le catalogue joueur.`
        : `Le défi "${chal.title}" a été masqué du catalogue joueur (historique conservé).`,
      timestamp: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
    })
  } catch (err) {
    notifStore.addNotification({
      id: Date.now(),
      title: 'ERREUR STATUT',
      category: 'FIRST_BLOOD',
      message: 'Impossible de modifier le statut du défi.',
      timestamp: new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
    })
  }
}
</script>

<template>
  <div class="space-y-8 font-inter text-slate-100 py-4">
    <!-- ========================================== -->
    <!-- 1. HEADER ADMIN                            -->
    <!-- ========================================== -->
    <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-[#333f59]/60 pb-6">
      <div class="space-y-1">
        <div class="flex items-center gap-2">
          <span class="w-2.5 h-2.5 rounded-full bg-[#ff3e3e] animate-pulse"></span>
          <span class="text-xs font-bold text-[#ff3e3e] uppercase tracking-wider font-rajdhani">
            Console d'Administration
          </span>
          <span class="text-slate-600">•</span>
          <span class="px-2 py-0.5 rounded bg-[#ffcc00]/20 text-[#ffcc00] border border-[#ffcc00]/40 text-[10px] font-mono font-bold">
            RESTREINT ROOT
          </span>
        </div>
        <h1 class="text-2xl sm:text-3xl font-black uppercase tracking-tight text-white font-inter">
          Administration // Catalogue V1 (Web HTTPS)
        </h1>
        <p class="text-xs text-slate-400 font-mono">
          Gestion du cycle de vie des conteneurs Docker autorisés (whitelist ctf/*) • Historique BD conservé
        </p>
      </div>

      <!-- Action: Create Challenge Button -->
      <button
        type="button"
        class="bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] hover:from-[#004e7a]/90 hover:to-[#7ec8ff]/90 text-white font-rajdhani font-bold px-5 py-2.5 rounded-lg text-sm uppercase tracking-wider shadow-lg shadow-[#004e7a]/30 transition-all flex items-center justify-center gap-2 cursor-pointer shrink-0"
        @click="openCreateModal"
      >
        <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M12 4v16m8-8H4" />
        </svg>
        <span>Nouveau Défi</span>
      </button>
    </div>

    <!-- ========================================== -->
    <!-- 2. CONTROLS: FILTERS & STATS               -->
    <!-- ========================================== -->
    <div class="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
      <!-- Search Input -->
      <div class="md:col-span-6 relative">
        <span class="absolute inset-y-0 left-0 pl-3 flex items-center text-slate-400 pointer-events-none">
          <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
        </span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Rechercher par titre ou image Docker (ex: ctf/web-...)"
          class="w-full bg-[#162545]/70 border border-[#333f59] focus:border-[#7ec8ff] text-white placeholder-slate-500 rounded-lg pl-9 pr-4 py-2 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
        />
      </div>

      <!-- Category Filter -->
      <div class="md:col-span-4">
        <select
          v-model="selectedCategory"
          class="w-full bg-[#162545]/70 border border-[#333f59] focus:border-[#7ec8ff] text-slate-200 rounded-lg px-3 py-2 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
        >
          <option value="ALL">Toutes les catégories officielles</option>
          <option v-for="cat in categories" :key="cat" :value="cat">
            {{ cat }}
          </option>
        </select>
      </div>

      <!-- Stats Pill -->
      <div class="md:col-span-2 text-right">
        <span class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#162545] border border-[#333f59] text-xs font-mono text-slate-300">
          <span class="text-emerald-400 font-bold">{{ activeCount }}</span> / {{ challengesList.length }} actifs
        </span>
      </div>
    </div>

    <!-- ========================================== -->
    <!-- 3. TABLEAU DE GESTION DES DÉFIS            -->
    <!-- ========================================== -->
    <div class="relative bg-[#162545]/40 border border-[#333f59] rounded-xl backdrop-blur-sm">
      <!-- Tech Corner Brackets -->
      <span class="absolute -top-px -left-px w-4 h-4 border-t-2 border-l-2 border-white rounded-tl-xl pointer-events-none z-10"></span>
      <span class="absolute -top-px -right-px w-4 h-4 border-t-2 border-r-2 border-white rounded-tr-xl pointer-events-none z-10"></span>
      <span class="absolute -bottom-px -left-px w-4 h-4 border-b-2 border-l-2 border-white rounded-bl-xl pointer-events-none z-10"></span>
      <span class="absolute -bottom-px -right-px w-4 h-4 border-b-2 border-r-2 border-white rounded-br-xl pointer-events-none z-10"></span>

      <div class="overflow-x-auto rounded-xl overflow-hidden">
        <table class="w-full text-left font-rajdhani border-collapse">
          <thead>
            <tr class="border-b border-[#333f59] text-xs font-bold uppercase tracking-wider text-slate-400 bg-[#0a1a2f]/60">
              <th class="py-3.5 px-4">Titre du Défi</th>
              <th class="py-3.5 px-4">Catégorie</th>
              <th class="py-3.5 px-4 text-center">Type d'accès</th>
              <th class="py-3.5 px-4 text-center">Statut</th>
              <th class="py-3.5 px-4 text-center">Points</th>
              <th class="py-3.5 px-4">Ressource / Image Docker</th>
              <th class="py-3.5 px-4 text-right">Actions</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#333f59]/40 text-sm">
            <tr
              v-for="chal in filteredChallenges"
              :key="chal.id"
              :class="[
                chal.isActive === false ? 'opacity-60 bg-[#0a1a2f]/40' : 'hover:bg-[#162545]/70',
                'transition-colors'
              ]"
            >
              <!-- Title & ID -->
              <td class="py-3.5 px-4">
                <div class="font-bold text-white font-mono text-xs sm:text-sm">
                  {{ chal.title }}
                </div>
                <div class="text-[10px] font-mono text-slate-500">
                  ID: {{ chal.id }} • Timeout: {{ chal.timeoutMinutes || 60 }} min
                </div>
              </td>

              <!-- Category & Subcategory -->
              <td class="py-3.5 px-4">
                <span class="px-2 py-0.5 rounded border text-[11px] font-mono" :class="chal.badgeColor || 'text-blue-400 bg-blue-500/10 border-blue-500/30'">
                  {{ chal.category }}<template v-if="chal.subcategory"> • {{ chal.subcategory }}</template>
                </span>
              </td>

              <!-- Type d'accès Badge -->
              <td class="py-3.5 px-4 text-center">
                <span
                  :class="[
                    (chal.type_acces || 'web') === 'web'
                      ? 'text-[#7ec8ff] bg-[#004e7a]/30 border-[#7ec8ff]/40'
                      : chal.type_acces === 'fichier'
                        ? 'text-amber-400 bg-amber-500/10 border-amber-500/40'
                        : 'text-purple-400 bg-purple-500/10 border-purple-500/40',
                    'px-2 py-0.5 rounded border font-mono text-[10px] font-bold uppercase'
                  ]"
                >
                  {{ chal.type_acces || 'web' }}
                </span>
              </td>

              <!-- Active / Inactive Status Badge -->
              <td class="py-3.5 px-4 text-center">
                <span
                  v-if="chal.isActive !== false"
                  class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-emerald-400 font-mono text-[10px] font-bold uppercase"
                >
                  <span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
                  ACTIF
                </span>
                <span
                  v-else
                  class="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#ff3e3e]/15 border border-[#ff3e3e]/40 text-[#ff3e3e] font-mono text-[10px] font-bold uppercase"
                >
                  <span class="w-1.5 h-1.5 rounded-full bg-[#ff3e3e]"></span>
                  DÉSACTIVÉ
                </span>
              </td>

              <!-- Points -->
              <td class="py-3.5 px-4 text-center font-mono font-bold text-[#7ec8ff]">
                {{ chal.points }} pts
              </td>

              <!-- Resource: Docker Image or File URL -->
              <td class="py-3.5 px-4">
                <div v-if="(chal.type_acces || 'web') === 'web'" class="flex items-center gap-1.5 font-mono text-xs">
                  <span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
                  <code class="px-2 py-0.5 rounded bg-[#0a1a2f] border border-[#333f59] text-emerald-400 font-bold">
                    {{ chal.dockerImage || `ctf/${chal.id}:1.0` }}
                  </code>
                </div>
                <div v-else-if="chal.type_acces === 'fichier'" class="flex items-center gap-1.5 font-mono text-xs">
                  <span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span>
                  <code class="px-2 py-0.5 rounded bg-[#0a1a2f] border border-[#333f59] text-amber-300 font-bold truncate max-w-[220px]">
                    {{ chal.fichier_url }}
                  </code>
                </div>
                <div v-else class="font-mono text-xs text-purple-400">
                  Tunnel OpenVPN (V2)
                </div>
              </td>

              <!-- Actions (Edit & Toggle Status) -->
              <td class="py-3.5 px-4 text-right">
                <div class="flex items-center justify-end gap-2 font-rajdhani text-xs font-bold uppercase">
                  <!-- Edit Button -->
                  <button
                    type="button"
                    class="px-2.5 py-1 rounded border border-[#333f59] bg-[#0a1a2f] hover:border-[#7ec8ff] text-slate-300 hover:text-[#7ec8ff] transition-all cursor-pointer"
                    title="Modifier ce défi"
                    @click="openEditModal(chal)"
                  >
                    Éditer
                  </button>

                  <!-- Toggle Active / Disabled Button -->
                  <button
                    type="button"
                    :class="[
                      chal.isActive !== false
                        ? 'border-[#ff3e3e]/40 bg-[#ff3e3e]/10 hover:bg-[#ff3e3e]/20 text-[#ff3e3e]'
                        : 'border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400',
                      'px-2.5 py-1 rounded border transition-all cursor-pointer min-w-[92px]'
                    ]"
                    :title="chal.isActive !== false ? 'Désactiver ce défi du catalogue joueur' : 'Réactiver ce défi'"
                    @click="toggleChallengeStatus(chal)"
                  >
                    {{ chal.isActive !== false ? 'Désactiver' : 'Réactiver' }}
                  </button>
                </div>
              </td>
            </tr>

            <tr v-if="filteredChallenges.length === 0">
              <td colspan="7" class="py-12 text-center text-slate-500 font-mono text-xs">
                <template v-if="selectedCategory !== 'ALL' && selectedCategory !== 'Web'">
                  Disponible en V2 — OpenVPN (aucun défi {{ selectedCategory }} actif en V1).
                </template>
                <template v-else>
                  Aucun défi ne correspond aux critères de recherche.
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- ========================================== -->
    <!-- 4. MODAL FORM: CRÉATION / ÉDITION          -->
    <!-- ========================================== -->
    <div
      v-if="isModalOpen"
      class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm overflow-y-auto"
    >
      <div class="relative w-full max-w-2xl bg-[#162545] border-2 border-[#333f59] rounded-2xl p-6 sm:p-8 shadow-2xl space-y-6 my-8 font-inter">
        <!-- Tech Corner Accents -->
        <span class="absolute -top-[2px] -left-[2px] w-5 h-5 border-t-2 border-l-2 border-white rounded-tl-2xl pointer-events-none"></span>
        <span class="absolute -top-[2px] -right-[2px] w-5 h-5 border-t-2 border-r-2 border-white rounded-tr-2xl pointer-events-none"></span>
        <span class="absolute -bottom-[2px] -left-[2px] w-5 h-5 border-b-2 border-l-2 border-white rounded-bl-2xl pointer-events-none"></span>
        <span class="absolute -bottom-[2px] -right-[2px] w-5 h-5 border-b-2 border-r-2 border-white rounded-br-2xl pointer-events-none"></span>

        <!-- Modal Header -->
        <div class="flex items-center justify-between border-b border-[#333f59]/60 pb-4">
          <div class="space-y-1">
            <span class="text-[10px] font-mono text-[#7ec8ff] uppercase tracking-wider">
              {{ isEditMode ? 'MODIFICATION DE DÉFI' : 'CRÉATION DE NOUVEAU CONTENEUR' }}
            </span>
            <h2 class="text-xl font-black uppercase text-white font-inter">
              {{ isEditMode ? `Éditer : ${formData.title}` : 'Configurer un Défi Web HTTPS' }}
            </h2>
          </div>
          <button
            type="button"
            class="text-slate-400 hover:text-white p-1 rounded transition-colors"
            @click="isModalOpen = false"
          >
            <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <!-- Form Body -->
        <form class="space-y-4 text-xs font-mono" @submit.prevent="handleSubmit">
          <!-- Row 1: Title & Category -->
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div class="space-y-1">
              <label class="block text-slate-300 uppercase tracking-wider font-bold">
                Titre du Défi *
              </label>
              <input
                v-model="formData.title"
                type="text"
                placeholder="ex: XSS Reflected via Search"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
              <span v-if="formErrors.title" class="text-[#ff3e3e] text-[10px]">
                {{ formErrors.title }}
              </span>
            </div>

            <div class="grid grid-cols-2 gap-2">
              <div class="space-y-1">
                <label class="block text-slate-300 uppercase tracking-wider font-bold">
                  Catégorie BD *
                </label>
                <select
                  v-model="formData.category"
                  class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white px-2.5 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
                >
                  <option v-for="cat in categories" :key="cat" :value="cat">
                    {{ cat }}
                  </option>
                </select>
              </div>
              <div class="space-y-1">
                <label class="block text-slate-300 uppercase tracking-wider font-bold">
                  Sous-catégorie
                </label>
                <select
                  v-model="formData.subcategory"
                  class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white px-2.5 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
                >
                  <option v-for="sub in webSubcategories" :key="sub" :value="sub">
                    {{ sub }}
                  </option>
                </select>
              </div>
            </div>
          </div>

          <!-- Row 1.5: Type d'accès (web, fichier, vpn) -->
          <div class="space-y-1">
            <label class="block text-slate-300 uppercase tracking-wider font-bold">
              Type d'accès (v_catalogue) *
            </label>
            <select
              v-model="formData.type_acces"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-[#7ec8ff] font-bold px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            >
              <option v-for="t in accessTypes" :key="t.value" :value="t.value">
                {{ t.label }}
              </option>
            </select>
          </div>

          <!-- Row 2: Difficulty, Points (Official Scale) & Timeout -->
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div class="space-y-1">
              <label class="block text-slate-300 uppercase tracking-wider font-bold">
                Difficulté (1 à 5)
              </label>
              <select
                v-model.number="formData.difficulty"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-[#ffcc00] font-bold px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
                @change="onDifficultyChange"
              >
                <option :value="1">★☆☆☆☆ (50 pts)</option>
                <option :value="2">★★☆☆☆ (100 pts)</option>
                <option :value="3">★★★☆☆ (150 pts)</option>
                <option :value="4">★★★★☆ (200 pts)</option>
                <option :value="5">★★★★★ (300 pts)</option>
              </select>
            </div>

            <div class="space-y-1">
              <label class="block text-slate-300 uppercase tracking-wider font-bold">
                Points (Barème BD) *
              </label>
              <input
                v-model.number="formData.points"
                type="number"
                min="50"
                max="500"
                step="50"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
              <span v-if="formErrors.points" class="text-[#ff3e3e] text-[10px]">
                {{ formErrors.points }}
              </span>
            </div>

            <div class="space-y-1">
              <label class="block text-slate-300 uppercase tracking-wider font-bold">
                Timeout (min)
              </label>
              <input
                v-model.number="formData.timeoutMinutes"
                type="number"
                min="15"
                max="180"
                step="15"
                class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
              />
            </div>
          </div>

          <!-- Technical Description -->
          <div class="space-y-1">
            <label class="block text-slate-300 uppercase tracking-wider font-bold">
              Description Technique (Scénario, Vulnérabilité, Indices) *
            </label>
            <textarea
              v-model="formData.description"
              rows="4"
              placeholder="Expliquez le contexte technique, la cible, et les contraintes sans donner directement la solution..."
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-white px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all font-inter text-xs leading-relaxed"
            ></textarea>
            <span v-if="formErrors.description" class="text-[#ff3e3e] text-[10px]">
              {{ formErrors.description }}
            </span>
          </div>

          <!-- Flag Solution -->
          <div class="space-y-1">
            <div class="flex items-center justify-between">
              <label class="block text-slate-300 uppercase tracking-wider font-bold">
                Flag Secret Validant *
              </label>
              <span class="text-[10px] text-slate-500">Format strict: CTF{...}</span>
            </div>
            <input
              v-model="formData.flag"
              type="text"
              placeholder="CTF{example_flag_here}"
              class="w-full bg-[#0a1a2f] border border-[#333f59] focus:border-[#7ec8ff] text-[#7ec8ff] font-bold px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
            <span v-if="formErrors.flag" class="text-[#ff3e3e] text-[10px]">
              {{ formErrors.flag }}
            </span>
          </div>

          <!-- CONDITIONAL RESOURCE FIELD BY type_acces -->
          <!-- 1. WEB : DOCKER IMAGE WITH STRICT WHITELIST RULE -->
          <div
            v-if="formData.type_acces === 'web'"
            class="space-y-1 p-3.5 bg-[#0a1a2f] border-2 rounded-xl"
            :class="formErrors.dockerImage ? 'border-[#ff3e3e]' : 'border-[#333f59]'"
          >
            <div class="flex items-center justify-between">
              <label class="block text-slate-200 uppercase tracking-wider font-bold flex items-center gap-2">
                <svg class="w-4 h-4 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
                </svg>
                <span>Image Docker (Whitelist Orchestrateur VM 2) *</span>
              </label>
              <span class="text-[10px] text-emerald-400 font-bold bg-emerald-500/10 px-2 py-0.5 rounded border border-emerald-500/30">
                OBLIGATOIRE: ctf/*
              </span>
            </div>

            <input
              v-model="formData.dockerImage"
              type="text"
              placeholder="ctf/nom-du-defi:1.0"
              class="w-full bg-[#162545] border border-[#333f59] focus:border-[#7ec8ff] text-emerald-300 font-bold px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />

            <!-- Error message if whitelist rule violated -->
            <p v-if="formErrors.dockerImage" class="text-[#ff3e3e] text-[11px] font-semibold mt-1 flex items-center gap-1.5">
              <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              <span>{{ formErrors.dockerImage }}</span>
            </p>
            <p v-else class="text-[10px] text-slate-400 mt-0.5">
              L'orchestrateur Docker Swarm rejette tout conteneur ne démarrant pas par le préfixe <code class="text-white">ctf/</code>.
            </p>
          </div>

          <!-- 2. FICHIER : DOWNLOAD URL -->
          <div
            v-else-if="formData.type_acces === 'fichier'"
            class="space-y-1 p-3.5 bg-[#0a1a2f] border-2 rounded-xl"
            :class="formErrors.fichier_url ? 'border-[#ff3e3e]' : 'border-[#333f59]'"
          >
            <div class="flex items-center justify-between">
              <label class="block text-slate-200 uppercase tracking-wider font-bold">
                URL du fichier à télécharger (fichier_url) *
              </label>
              <span class="text-[10px] text-amber-400 font-bold bg-amber-500/10 px-2 py-0.5 rounded border border-amber-500/30">
                SANS CONTENEUR
              </span>
            </div>
            <input
              v-model="formData.fichier_url"
              type="text"
              placeholder="/downloads/capture_suspecte.pcap"
              class="w-full bg-[#162545] border border-[#333f59] focus:border-[#7ec8ff] text-amber-300 font-bold px-3 py-2 rounded-lg focus:outline-none focus:ring-1 focus:ring-[#7ec8ff] transition-all"
            />
            <p v-if="formErrors.fichier_url" class="text-[#ff3e3e] text-[11px] font-semibold mt-1">
              {{ formErrors.fichier_url }}
            </p>
          </div>

          <!-- 3. VPN : INFO V2 -->
          <div
            v-else
            class="p-3.5 bg-[#0a1a2f] border border-purple-500/40 rounded-xl text-[11px] text-purple-300"
          >
            Ce défi sera marqué <code class="text-white">type_acces = 'vpn'</code> et restera masqué du catalogue V1 (réservé au déploiement OpenVPN V2).
          </div>

          <!-- Modal Actions -->
          <div class="flex items-center justify-end gap-3 pt-4 border-t border-[#333f59]/60 font-rajdhani font-bold text-xs uppercase tracking-wider">
            <button
              type="button"
              class="px-4 py-2.5 rounded-lg border border-[#333f59] bg-[#0a1a2f] text-slate-300 hover:text-white transition-colors cursor-pointer"
              @click="isModalOpen = false"
            >
              Annuler
            </button>
            <button
              type="submit"
              :disabled="isSubmitting"
              class="px-6 py-2.5 rounded-lg bg-gradient-to-r from-[#004e7a] to-[#7ec8ff] text-white hover:opacity-90 transition-all shadow-lg shadow-[#004e7a]/30 cursor-pointer disabled:opacity-50"
            >
              {{ isSubmitting ? 'Traitement...' : (isEditMode ? 'Mettre à jour' : 'Enregistrer le Défi') }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>
