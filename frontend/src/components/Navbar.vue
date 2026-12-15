<template>
  <header>
    <nav class="navbar navbar-expand-xl navbar-dark">
      <div class="container-fluid">
        <!-- Brand -->
        <RouterLink class="navbar-brand" to="/">
          <img src="../assets/NUM-SAR-LOGO-POS-DE-RGB.png" alt="NUM-SAR Logo" class="brand-logo" />
        </RouterLink>

        <!-- Toggler -->
        <button
          class="navbar-toggler"
          type="button"
          data-bs-toggle="collapse"
          :data-bs-target="`#${collapseId}`"
          :aria-controls="collapseId"
          aria-expanded="false"
          aria-label="Toggle navigation"
        >
          <span class="navbar-toggler-icon"></span>
        </button>

        <!-- Collapsible content -->
        <div class="collapse navbar-collapse" :id="collapseId">
          <!-- Left nav -->
          <ul class="navbar-nav me-auto mb-0 align-items-start">
            <li class="nav-item">
              <RouterLink class="nav-link" to="/" active-class="active" @click="closeNavbar">Home</RouterLink>
            </li>
            <li class="nav-item dropdown">
              <a
                class="nav-link dropdown-toggle"
                href="#"
                role="button"
                :aria-expanded="uploadDropdownOpen"
                @click.prevent="toggleUploadDropdown"
              >
                Data Upload
              </a>
              <ul class="dropdown-menu" :class="{ show: uploadDropdownOpen }">
                <li>
                  <RouterLink class="dropdown-item" to="/upload/gensurv" @click="closeUploadDropdown">Gensurv</RouterLink>
                </li>
                <li>
                  <RouterLink class="dropdown-item" to="/upload/num-sar" @click="closeUploadDropdown">NUM-SAR</RouterLink>
                </li>
                <li>
                  <RouterLink class="dropdown-item" to="/upload/cogdat" @click="closeUploadDropdown">COGDAT</RouterLink>
                </li>
              </ul>
            </li>
            <li class="nav-item">
              <RouterLink class="nav-link" to="/dashboard" active-class="active" @click="closeNavbar">Dashboard</RouterLink>
            </li>
            <li class="nav-item">
              <RouterLink class="nav-link" to="/results" active-class="active" @click="closeNavbar">Results</RouterLink>
            </li>
            <li class="nav-item">
              <RouterLink class="nav-link" to="/statistics" active-class="active" @click="closeNavbar">Statistics</RouterLink>
            </li>
            <li v-if="auth.isAuthenticated" class="nav-item">
              <RouterLink class="nav-link" to="/epidemiology" active-class="active" @click="closeNavbar">Epidemiology</RouterLink>
            </li>
            <!-- <li class="nav-item">
              <RouterLink class="nav-link" to="/search" active-class="active">Search</RouterLink>
            </li> -->
            <!-- <li class="nav-item dropdown">
              <a class="nav-link dropdown-toggle" href="#" id="helpDropdown" role="button" data-bs-toggle="dropdown" aria-expanded="false" @click.prevent>
                Help
              </a>
              <ul class="dropdown-menu" aria-labelledby="helpDropdown">
                <li class="dropdown-item">
                  <RouterLink to="/help/gensurv" @click="closeNavbar">Gensurv</RouterLink>
                </li>
                <li class="dropdown-item">
                  <RouterLink to="/help/num-sar" @click="closeNavbar">NUM-SAR</RouterLink>
                </li>
              </ul>
            </li> -->

            <li class="nav-item dropdown">
              <a
                class="nav-link dropdown-toggle"
                href="#"
                role="button"
                :aria-expanded="helpDropdownOpen"
                @click.prevent="toggleHelpDropdown"
              >
                Help
              </a>
              <ul class="dropdown-menu" :class="{ show: helpDropdownOpen }">
                <li>
                  <RouterLink class="dropdown-item" to="/help/gensurv" @click="closeDropdown">Gensurv</RouterLink>
                </li>
                <li>
                  <RouterLink class="dropdown-item" to="/help/num-sar" @click="closeDropdown">NUM-SAR</RouterLink>
                </li>
                <li>
                  <RouterLink class="dropdown-item" to="/help/cogdat" @click="closeDropdown">COGDAT</RouterLink>
                </li>
              </ul>
            </li>

            <li class="nav-item">
              <RouterLink class="nav-link" to="/about" active-class="active" @click="closeNavbar">About</RouterLink>
            </li>
          </ul>

          <!-- Content language toggle - Home/About only -->
          <div v-if="isHomeOrAbout" class="lang-toggle me-3" role="group" aria-label="Content language">
            <button
              type="button"
              class="lang-btn"
              :class="{ active: contentLang.lang === 'de' }"
              @click="contentLang.setLang('de')"
            >
              DE
            </button>
            <button
              type="button"
              class="lang-btn"
              :class="{ active: contentLang.lang === 'en' }"
              @click="contentLang.setLang('en')"
            >
              EN
            </button>
          </div>

          <!-- Right auth nav -->
          <ul class="navbar-nav mb-0 me-3 align-items-start">
            <template v-if="auth.isAuthenticated && auth.username">
              <li v-if="auth.isHijacked" class="nav-item">
                <button class="btn btn-warning btn-sm" type="button" @click="onReleaseHijack">
                  Return to admin
                </button>
              </li>
              <li class="nav-item">
                <span class="nav-link">Welcome, {{ auth.username }}!</span>
              </li>
              <li class="nav-item">
                <!-- Button styled like nav-link -->
                <button class="nav-link btn btn-link p-0" type="button" @click="onLogout">
                  Logout
                </button>
              </li>
            </template>

            <template v-else>
              <li class="nav-item">
                <RouterLink class="nav-link" to="/register" active-class="active" @click="closeNavbar">Register</RouterLink>
              </li>
              <li class="nav-item">
                <RouterLink class="nav-link" to="/login" active-class="active" @click="closeNavbar">Login</RouterLink>
              </li>
            </template>
          </ul>

          <!-- Commented out code for search functionality -->
          <!-- <form class="d-flex align-items-start mb-0" role="search" @submit.prevent="onSubmitSearch">
            <input
              v-model="query"
              class="form-control me-2"
              type="search"
              name="query"
              placeholder="Search..."
              aria-label="Search"
              style="width: 200px; height: 38px;"
            />
            <button class="btn btn-outline-primary" type="submit" style="height: 38px; padding: 0 12px;">
              <i class="fas fa-search"></i>
            </button>
          </form> -->
        </div>
      </div>
    </nav>
  </header>
</template>

<script setup>
import router from "../router"
import { ref, onMounted, computed } from "vue";
import { useRoute } from "vue-router";
import { useAuthStore } from "@/stores/auth";
import { useContentLanguageStore } from "@/stores/contentLanguage";
import { Collapse } from "bootstrap";

const auth = useAuthStore();
const contentLang = useContentLanguageStore();
const route = useRoute();
const BILINGUAL_PATHS = new Set(["/", "/about", "/impressum", "/contact", "/privacy", "/accessibility"]);
const isHomeOrAbout = computed(() => BILINGUAL_PATHS.has(route.path));
const collapseId = "navbarSupportedContent";
let collapseInstance = null;
const uploadDropdownOpen = ref(false);
const helpDropdownOpen = ref(false);

onMounted(() => {
  const elem = document.getElementById(collapseId);
  if (elem) {
    collapseInstance = new Collapse(elem, { toggle: false });
  }

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".nav-item.dropdown")) {
      closeDropdowns();
    }
  });
});

function closeDropdowns() {
  uploadDropdownOpen.value = false;
  helpDropdownOpen.value = false;
}

function toggleUploadDropdown() {
  uploadDropdownOpen.value = !uploadDropdownOpen.value;
  helpDropdownOpen.value = false;
}

function toggleHelpDropdown() {
  helpDropdownOpen.value = !helpDropdownOpen.value;
  uploadDropdownOpen.value = false;
}

function closeNavbar() {
  if (collapseInstance) {
    collapseInstance.hide();
  }
}

function closeUploadDropdown() {
  uploadDropdownOpen.value = false;
  closeNavbar();
}

function closeDropdown() {
  helpDropdownOpen.value = false;
  closeNavbar();
}

function onLogout() {
  closeNavbar();
  auth.logout();
  router.push('/logout')
}

async function onReleaseHijack() {
  closeNavbar();
  await auth.releaseHijack();
  router.push('/');
}
// Emits
const emit = defineEmits(["logout", "search"]);

// Local state
const query = ref("");

function onSubmitSearch() {
  emit("search", query.value);
}
</script>

<style scoped>
/* This matches your old base.html global header rules.
   If you already put these in a global CSS file, you can delete them here. */

header {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 1050;
  width: 100%;
  padding: 0;
}

header .navbar {
  background: linear-gradient(90deg, var(--num-aqua) 0%, var(--num-slate) 100%) !important;
  padding: 4px 24px 4px 8px;
  box-shadow: 0 2px 10px rgba(16, 24, 40, 0.12);
}

header .navbar-brand {
  margin-right: 0.5rem;
}

header .navbar-brand img {
  height: 56px;
}

header .navbar-brand .brand-logo {
  height: 56px;
  background: #ffffff;
  padding: 4px 10px;
  border-radius: 6px;
}

header .nav-link {
  color: #ffffff !important;
  font-weight: 500;
  padding: 10px 15px !important;
  transition: color 0.2s ease;
}

header .nav-link:hover,
header .nav-link:focus {
  color: var(--num-gold) !important;
}

header .nav-link.active,
header .nav-link.router-link-active {
  color: var(--num-gold) !important;
}

header .navbar-toggler {
  border-color: rgba(255, 255, 255, 0.4);
}

header .navbar-toggler-icon {
  background-image: url("data:image/svg+xml,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 30 30'%3e%3cpath stroke='rgba%28255, 255, 255, 0.85%29' stroke-linecap='round' stroke-miterlimit='10' stroke-width='2' d='M4 7h22M4 15h22M4 23h22'/%3e%3c/svg%3e");
}

header .dropdown-item.active,
header .dropdown-item:active {
  background-color: var(--num-aqua);
  color: #fff;
}

header .form-control {
  border: 1px solid rgba(255, 255, 255, 0.5);
}

header .form-control:focus {
  border-color: #fff;
  box-shadow: 0 0 0 0.2rem rgba(255, 255, 255, 0.25);
}

@media (max-width: 991px) {
  header .navbar-nav {
    align-items: flex-start !important;
  }
}

.lang-toggle {
  display: inline-flex;
  border: 1px solid #bbbbbb;
  border-radius: 999px;
  overflow: hidden;
  height: 32px;
  align-self: center;
}

.lang-btn {
  border: none;
  background: #ffffff;
  color: #333333;
  font-weight: 700;
  font-size: 0.8rem;
  padding: 0 1rem;
  cursor: pointer;
  text-decoration: underline;
  line-height: 1;
}

.lang-btn.active {
  background: #6c6c6c;
  color: #ffffff;
  text-decoration: none;
}

/* Optional: make the logout button look exactly like a link */
button.nav-link {
  text-decoration: none;
}
button.nav-link:focus {
  outline: none;
  box-shadow: none;
}
</style>
