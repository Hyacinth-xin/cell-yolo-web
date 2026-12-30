import { shallowRef } from 'vue'

// The sidebar is remounted on navigation. Keep the assistant itself in App.vue
// so that the current conversation and a manually dragged position survive.
export const assistantDock = shallowRef<HTMLElement | null>(null)
