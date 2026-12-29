import { onBeforeUnmount, onMounted } from 'vue'

/** 组件级轮询：挂载后立即执行（默认）并按间隔重复，卸载自动清理。 */
export function usePolling(task, interval, { immediate = true } = {}) {
  let timer = null
  onMounted(() => {
    if (immediate) task()
    timer = setInterval(task, interval)
  })
  onBeforeUnmount(() => {
    if (timer) clearInterval(timer)
  })
}
