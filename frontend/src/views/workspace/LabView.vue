<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import { ArrowLeft, UsersRound, RefreshCw } from 'lucide-vue-next'
import { useUserStore } from '@/stores/userStore'
import Sidebar from '@/components/common/layout/Sidebar.vue'
import { errorText, dateText, type WorkspaceEvent } from './workspace'
import './workspace.css'

interface Lab {
  models:{id:number;owner:string;name:string}[]
  available:{id:number;model_name:string}[]
  members:{member:string;curator:boolean}[]
  logs:WorkspaceEvent[]
}
const router = useRouter()
const user = useUserStore()
const state = ref<Lab>()
const member = ref('')
const curator = ref(false)
const model = ref<number>()
const busy = ref(false)
const error = ref('')
async function refresh(change?:Record<string,unknown>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (change) await axios.post('/api/lab/', change)
    await user.refreshSession()
    if (!user.lab.access) { await router.replace('/cellTracking'); return }
    state.value = (await axios.get<Lab>('/api/lab/')).data
    member.value = ''
    model.value = undefined
    curator.value = false
  } catch (e) {
    error.value = errorText(e)
    if (axios.isAxiosError(e) && [401,403,404].includes(e.response?.status ?? 0)) {
      await user.refreshSession()
      if (!user.lab.access) await router.replace('/cellTracking')
    }
  } finally { busy.value = false }
}
function remove(name:string) {
  if (window.confirm('移除该成员的实验室访问权并撤下其公共模型？个人数据与项目权限将保留。')) {
    void refresh({action:'remove',member:name})
  }
}
onMounted(() => refresh())
</script>

<template>
  <div class="ct-workspace">
    <Sidebar class="workspace-sidebar"/>
    <main :aria-busy="busy">
      <div class="desk">
        <RouterLink class="plain row" to="/cellTracking"><ArrowLeft :size="16"/>返回分析</RouterLink>
        <header class="row apart">
          <h1 class="row"><UsersRound :size="26"/>实验室管理</h1>
          <button :disabled="busy" @click="refresh()"><RefreshCw :size="15"/>刷新</button>
        </header>
        <p v-if="error" role="alert" class="warning">{{ error }}</p>
        <div v-if="state" class="vstack">
          <section v-if="user.lab.admin" class="deck vstack">
            <h2>实验室成员 · {{ state.members.length }}</h2>
            <p>使用已有账号加入实验室。项目资料需要项目成员单独授权。取消发布权会撤下该成员的公共模型。</p>
            <form class="row" @submit.prevent="refresh({action:'member', member,curator})">
              <input class="stretch" v-model.trim="member" placeholder="用户名" required maxlength="100"/>
              <select aria-label="成员角色" v-model="curator">
                <option :value="false">普通成员</option><option :value="true">可发布模型</option>
              </select>
              <button class="primary" :disabled="busy || !member">添加或更新</button>
            </form>
            <div class="row separate" v-for="m in state.members" :key="m.member">
              <span class="stretch">{{ m.member }}</span>
              <span class="tag">{{ m.curator ? '可发布模型' : '普通成员' }}</span>
              <button :disabled="busy" @click="member=m.member;curator=m.curator">编辑</button>
              <button :disabled="busy" @click="remove(m.member)">移除</button>
            </div>
          </section>
          <section class="deck vstack">
            <h2>公共模型 · {{ state.models.length }}</h2>
            <p>仅发布有权共享的权重文件。成员下载后可在个人模型管理中上传使用。</p>
            <div v-if="user.lab.curator" class="row">
              <select aria-label="个人模型" v-model="model" class="stretch">
                <option :value="undefined">选择个人模型</option>
                <option v-for="m in state.available" :key="m.id" :value="m.id">{{ m.model_name }}</option>
              </select>
              <button :disabled="busy || !model" @click="refresh({action:'publish',id:model})">发布到实验室</button>
            </div>
            <div v-for="m in state.models" :key="m.id" class="row separate">
              <span class="stretch">{{ m.name }}</span><small>发布人 {{ m.owner }}</small>
              <a class="click" :href="'/api/lab/models/'+m.id+'/'">下载</a>
              <button v-if="user.lab.admin || m.owner===user.currentUser?.username"
                :disabled="busy" @click="refresh({action:'withdraw',id:m.id})">撤下</button>
            </div>
          </section>
          <details v-if="user.lab.admin" class="deck">
            <summary>管理日志 · 最近 50 条</summary>
            <div class="vstack">
              <div class="row apart separate" v-for="(log,i) in state.logs" :key="i">
                <span>{{ log.actor }} · {{ log.action }}</span><small>{{ dateText(log.time) }}</small>
              </div>
            </div>
          </details>
        </div>
      </div>
    </main>
  </div>
</template>
