import { defineStore } from 'pinia'

export const useToastStore = defineStore('toast', {
  state: () => ({ items: [] }),
  actions: {
    push(message, type = 'info') {
      const id = `${Date.now()}-${Math.random().toString(16).slice(2)}`
      this.items.push({ id, message, type })
      setTimeout(() => this.dismiss(id), 3600)
    },
    error(message) {
      this.push(message, 'error')
    },
    dismiss(id) {
      this.items = this.items.filter((item) => item.id !== id)
    }
  }
})
