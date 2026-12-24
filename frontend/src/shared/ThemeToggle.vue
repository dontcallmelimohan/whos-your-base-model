<script setup lang="ts">
import { theme, toggleTheme } from './theme'
</script>

<template>
  <button
    type="button"
    class="icon-btn"
    :title="theme === 'dark' ? 'Use light theme' : 'Use dark theme'"
    :aria-label="theme === 'dark' ? 'Use light theme' : 'Use dark theme'"
    @click="toggleTheme"
  >
    <svg v-if="theme === 'dark'" aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
      <circle cx="12" cy="12" r="4.2" />
      <path d="M12 2.5v2.2M12 19.3v2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.9 19.1l1.6-1.6M17.5 6.5l1.6-1.6" stroke-linecap="round" />
    </svg>
    <svg v-else aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
      <path d="M20.5 14.6A8.6 8.6 0 1 1 9.4 3.5a6.9 6.9 0 0 0 11.1 11.1Z" stroke-linejoin="round" />
    </svg>
  </button>
</template>
