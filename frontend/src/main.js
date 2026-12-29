import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { Chart, registerables } from 'chart.js'
import App from './App.vue'
import router from './router'
import './styles/main.css'

Chart.register(...registerables)
Chart.defaults.color = '#8ea6b8'
Chart.defaults.font.family = '"Noto Sans SC", "Microsoft YaHei UI", sans-serif'
Chart.defaults.font.size = 11

createApp(App).use(createPinia()).use(router).mount('#app')
