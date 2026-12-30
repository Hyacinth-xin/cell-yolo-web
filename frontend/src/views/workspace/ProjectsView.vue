<script setup lang="ts">
import axios from 'axios'
import { computed, ref, onMounted } from 'vue'
import { ArrowLeft, FolderPlus, Folders, Plus, RefreshCw, Archive } from 'lucide-vue-next'
import Sidebar from '@/components/common/layout/Sidebar.vue'
import { useUserStore } from '@/stores/userStore'
import { useToast } from '@/composables/useToast'
import TaskPanel from './TaskPanel.vue'
import { dateText, errorText, type Details, type Project } from './workspace'
import './workspace.css'

const user = useUserStore()
const { showToast } = useToast()
const busy = ref(false)
const error = ref('')
const projects = ref<Project[]>([])
const project = ref<Details>()
const creating = ref(false)
const adding = ref(false)
const title = ref('')
const purpose = ref('')
const member = ref('')
const group = ref('')
const sample = ref('')
const groupId = ref<number|null>(null)
const conditions = ref('')
const task = ref('')
const tab = ref('tasks')
const groupFilter = ref('')
const reviewOnly = ref(false)
const pending = computed(() => project.value?.items.filter(t => t.versions.some(v =>
  v.status === 'pending' && v.reviewer === user.currentUser?.username)) ?? [])
const shown = computed(() => (reviewOnly.value ? pending.value : project.value?.items ?? [])
  .filter(t => !groupFilter.value || t.group === groupFilter.value))

async function run(job: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await job() }
  catch (e) {
    error.value = errorText(e)
    showToast(error.value, 'error')
    if (axios.isAxiosError(e) && [401,403,404].includes(e.response?.status ?? 0)) project.value = undefined
  } finally { busy.value = false }
}
async function refresh(id = project.value?.id) {
  projects.value = (await axios.get('/api/projects/')).data.projects
  const next = projects.value.find(p => p.id === id) ?? projects.value[0]
  if (project.value?.id !== next?.id) {
    project.value = undefined
    adding.value = false
    creating.value = false
    groupId.value = null
    tab.value = 'tasks'
    reviewOnly.value = false
    member.value = group.value = sample.value = conditions.value = groupFilter.value = task.value = ''
  }
  project.value = next ? (await axios.get<Details>('/api/projects/' + next.id + '/')).data : undefined
}
function create() {
  void run(async () => {
    const { data } = await axios.post('/api/projects/', {name:title.value, purpose:purpose.value})
    title.value = purpose.value = ''
    creating.value = false
    await refresh(data.id)
  })
}
function change(body: Record<string,unknown>) {
  void run(async () => {
    if (!project.value) return
    if (body.action === 'archive' && !window.confirm('归档后将永久锁定任务和成员名单，已有共享仍生效，结果所有者可撤销。确认归档？')) return
    if (body.action === 'remove' && !window.confirm('移除该成员并撤销项目访问权？其未提交任务将回到个人列表。')) return
    await axios.post('/api/projects/' + project.value.id + '/', body)
    if (body.action === 'attach') {
      adding.value = false
      task.value = conditions.value = sample.value = ''
      groupId.value = null
    }
    if (body.action === 'add') member.value = ''
    if (body.action === 'group') group.value = ''
    if (body.action === 'decide') reviewOnly.value = false
    showToast('项目已更新', 'success')
    await refresh()
  })
}
onMounted(() => run(() => refresh()))
</script>

<template>
  <div class="ct-workspace">
    <Sidebar class="workspace-sidebar" @storage-changed="run(() => refresh())"/>
    <main :aria-busy="busy">
      <div class="desk">
        <RouterLink class="plain row" to="/cellTracking"><ArrowLeft :size="16"/>返回分析</RouterLink>
        <header class="row apart">
          <h1 class="row"><Folders :size="25"/>科研项目</h1>
          <div class="row">
            <button :disabled="busy" @click="run(() => refresh())"><RefreshCw :size="15"/>刷新</button>
            <button v-if="projects.length" class="primary" :disabled="busy" @click="creating=!creating"><Plus :size="16"/>新建项目</button>
          </div>
        </header>
        <p v-if="error" class="warning" role="alert">{{ error }}</p>
        <div v-if="!busy && !error && !projects.length && !creating" class="empty deck vstack">
          <FolderPlus :size="38" color="var(--accent-blue)"/>
          <h2>把相关的分析放在一起</h2>
          <p>可以从历史任务开始。加入项目后，结果仍由你决定是否共享。</p>
          <div class="row">
            <button class="primary" @click="creating=true">创建第一个项目</button>
            <RouterLink class="click" to="/upload">直接分析</RouterLink>
          </div>
        </div>
        <form v-if="creating" class="deck vstack" @submit.prevent="create">
          <label>项目名称<input v-model.trim="title" required maxlength="100" placeholder="例如 HT22 细胞运动对比"/></label>
          <label>研究目的（可选）<textarea v-model.trim="purpose" maxlength="500" rows="2"/></label>
          <div class="row"><button class="primary" :disabled="busy || !title">创建项目</button>
            <button type="button" @click="creating=false">取消</button></div>
        </form>
        <section v-else-if="project" class="vstack">
          <div class="row apart">
            <select aria-label="切换项目" :value="project.id" :disabled="busy"
              @change="run(() => refresh(Number(($event.target as HTMLSelectElement).value)))">
              <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}{{ p.archived ? ' · 已归档' : '' }}</option>
            </select>
            <span class="muted">负责人 {{ project.owner }} · {{ project.members.length }} 名成员</span>
          </div>
          <p v-if="project.purpose">{{ project.purpose }}</p>
          <p v-if="project.archived" class="warning">项目已归档，内容只读。结果所有者仍可撤销已有共享。</p>
          <div class="tabs">
            <button :aria-pressed="tab==='tasks'" @click="tab='tasks'">分析与复核 · {{ project.items.length }}</button>
            <button :aria-pressed="tab==='team'" @click="tab='team'">成员与分组</button>
            <button v-if="project.mine" :aria-pressed="tab==='events'" @click="tab='events'">操作记录</button>
          </div>
          <template v-if="tab==='tasks'">
            <div class="row apart">
              <div class="row">
                <button :class="{primary:reviewOnly}" @click="reviewOnly=!reviewOnly">待我复核 {{ pending.length }}</button>
                <select v-if="project.groups.length" v-model="groupFilter" aria-label="按分组筛选">
                  <option value="">全部分组</option><option v-for="g in project.groups" :key="g.id">{{ g.name }}</option>
                </select>
              </div>
              <div v-if="!project.archived" class="row">
                <button @click="adding=!adding">关联历史任务</button>
                <RouterLink class="click primary" :to="{path:'/upload',query:{project:project.id}}"><Plus :size="15"/>新建分析</RouterLink>
              </div>
            </div>
            <form v-if="adding && !project.archived" class="deck vstack"
              @submit.prevent="change({action:'attach',task_id:task,group_id:groupId,sample,conditions})">
              <h3>从个人历史任务中选择</h3>
              <template v-if="project.available.length">
                <select aria-label="历史任务" v-model="task" required>
                  <option value="" disabled>选择已完成、还未关联项目的分析</option>
                  <option v-for="t in project.available" :key="t.task_id" :value="t.task_id">{{ t.task_name }} · {{ t.task_id.slice(0,8) }}</option>
                </select>
                <div class="grid2">
                  <label>实验分组<select v-model="groupId"><option :value="null">暂不分组</option>
                    <option v-for="g in project.groups" :key="g.id" :value="g.id">{{ g.name }}</option></select></label>
                  <label>样本编号（可选）<input v-model.trim="sample" maxlength="100"/></label>
                </div>
                <input v-model.trim="conditions" aria-label="实验条件" placeholder="实验条件（可选）" maxlength="500"/>
                <div><button class="primary" :disabled="busy || !task">关联任务</button></div>
              </template>
              <p v-else>目前没有可关联的已完成个人任务。</p>
            </form>
            <p v-if="!shown.length" class="empty deck">{{ reviewOnly ? '当前没有待你复核的结果' : '当前没有可见的分析。成员的结果需主动共享或提交复核。' }}</p>
            <TaskPanel v-for="item in shown" :key="item.id" :item="item" :project="project" :busy="busy" @change="change"/>
          </template>
          <template v-else-if="tab==='team'">
            <div class="grid2">
              <article class="deck vstack">
                <h2>项目成员</h2>
                <div v-for="m in project.members" :key="m" class="row apart">{{ m }}
                  <span v-if="m===project.owner" class="tag">负责人</span>
                  <button v-else-if="project.mine && !project.archived" :disabled="busy" @click="change({action:'remove',member:m})">移除</button>
                </div>
                <form v-if="project.mine && !project.archived" class="row" @submit.prevent="change({action:'add',member})">
                  <input class="stretch" v-model.trim="member" placeholder="已有账号的用户名" required maxlength="100"/>
                  <button :disabled="busy || !member">添加成员</button>
                </form>
              </article>
              <article class="deck vstack">
                <h2>实验分组</h2>
                <div class="row"><span v-for="g in project.groups" :key="g.id" class="tag">{{ g.name }}</span></div>
                <form v-if="project.mine && !project.archived" class="row" @submit.prevent="change({action:'group',name:group})">
                  <input v-model.trim="group" class="stretch" placeholder="例如 对照组" required maxlength="80"/>
                  <button :disabled="busy || !group">创建分组</button>
                </form>
              </article>
            </div>
            <div v-if="project.mine && !project.archived" class="row apart deck">
              <p>项目完成且无待复核结果后可归档，归档后保留历史并锁定修改。</p>
              <button :disabled="busy" @click="change({action:'archive'})"><Archive :size="16"/>归档项目</button>
            </div>
          </template>
          <section v-else class="deck vstack"><h2>最近 50 条操作</h2>
            <div class="row apart separate" v-for="(log,i) in project.logs" :key="i">
              <span>{{ log.actor }} · {{ log.action }}</span><small>{{ dateText(log.time) }}</small>
            </div>
          </section>
        </section>
      </div>
    </main>
  </div>
</template>
