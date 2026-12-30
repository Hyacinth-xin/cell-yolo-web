import { createRouter, createWebHistory } from 'vue-router'
import { useAnalysisStore } from '@/stores/analysisStore'
import { useUserStore } from '@/stores/userStore'
import CellTrackingView from '../views/home/CellTrackingView.vue'
import UploadView from '../views/analysis/UploadView.vue'
import ProgressView from '../views/analysis/ProgressView.vue'
import ResourceView from '../views/resource/ResourceView.vue'
import CompareView from '../views/compare/CompareView.vue'
import CompareResult from '../components/compare/CompareResult.vue'
import LoginView from '../views/auth/LoginView.vue'
import RegisterView from '../views/auth/RegisterView.vue'
import ImportView from '../views/import/ImportView.vue'
import DrawingCanvas from '@/components/analysis/chart-drawing/DrawingCanvas.vue'
import FreePlotView from '../views/analysis/FreePlotView.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginView,
    },
    {
      path: '/register',
      name: 'register',
      component: RegisterView,
    },
    {
      path: '/',
      name: 'home',
      redirect: () => {
        const userStore = useUserStore()
        return userStore.currentUser ? '/cellTracking' : '/login'
      },
    },
    {
      path: '/cellTracking',
      name: 'cellTracking',
      component: CellTrackingView,
    },
    {
      path: '/upload',
      name: 'upload',
      component: UploadView,
    },
    {
      path: '/progress/:taskId',
      name: 'progress',
      component: ProgressView,
    },
    {
      path: '/resource-manage',
      name: 'resourceManage',
      component: ResourceView,
    },
    {
      path: '/projects',
      name: 'projects',
      component: () => import('../views/workspace/ProjectsView.vue'),
    },
    {
      path: '/lab',
      name: 'lab',
      component: () => import('../views/workspace/LabView.vue'),
    },
    {
      path: '/storage',
      name: 'storage',
      component: () => import('../views/storage/StorageView.vue'),
    },
    {
      path: '/compare',
      name: 'compare',
      component: CompareView,
    },
    {
      path: '/compare/result',
      name: 'compareResult',
      component: CompareResult,
    },
    {
      path: '/import',
      name: 'import',
      component: ImportView,
    },

    {
      path: '/drawing-canvas',
      name: 'drawingCanvas',
      component: DrawingCanvas
    },
    {
      path: '/free-plot',
      name: 'freePlot',
      component: FreePlotView,
    },
  ],
})

// localStorage 只缓存显示信息，页面访问由当前服务端会话确认。
router.beforeEach(async (to) => {
  const user = useUserStore()
  if (to.name === 'login' || to.name === 'register') return true
  const previous = user.currentUser?.id
  try {
    await user.refreshSession()
  } catch {
    user.logout()
  }
  if (previous !== user.currentUser?.id) useAnalysisStore().resetHistory()
  if (!user.currentUser) return '/login'
  if (to.name === 'lab' && !user.lab.access) return '/cellTracking'
  return true
})

export default router
