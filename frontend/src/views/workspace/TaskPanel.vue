<script setup lang="ts">
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { frameBuffer } from './frameBuffer'
import { dateText, type Details, type Item } from './workspace'
import { useUserStore } from '@/stores/userStore'
import { useAnalysisStore } from '@/stores/analysisStore'
const props = defineProps<{item:Item; project:Details; busy:boolean}>()
const emit = defineEmits<{change:[body:Record<string,unknown>]}>()
const account = useUserStore()
const history = useAnalysisStore()
const others = computed(() => props.project.members.filter(m => m !== props.item.owner))
const latest = computed(() => props.item.versions[0])
const reviewer = computed(() => latest.value?.status === 'pending' && latest.value.reviewer === account.currentUser?.username)
const labels = {pending:'待复核', returned:'已退回', approved:'已通过'}
const show = ref(false)
const member = ref('')
const mode = ref('view')
const comment = ref('')
const note = ref('')
const frame = ref(1)
const track = ref('')
const missing = ref(false)
const videoUnavailable = ref(false)
const verifiedFrame = ref<number>()
const stage = ref<HTMLDivElement>()
const opened = ref(false)
const frameReady = computed(() => opened.value && !missing.value && verifiedFrame.value === frame.value)
let buffer: ReturnType<typeof frameBuffer> | undefined
function resetFrames() {
  buffer?.clear()
  buffer = undefined
  verifiedFrame.value = undefined
  stage.value?.replaceChildren()
  missing.value = false
}
function seek() {
  if (!stage.value || !opened.value) return
  missing.value = false
  buffer ??= frameBuffer(props.item.task_id, (image, index) => {
    stage.value?.replaceChildren(image)
    verifiedFrame.value = index
  }, () => {
    stage.value?.replaceChildren()
    verifiedFrame.value = undefined
    missing.value = true
  })
  void buffer.seek(frame.value)
}
watch([() => props.item, stage, opened], () => {
  resetFrames()
  if (!stage.value) opened.value = false
  else seek()
}, {flush:'post'})
watch(frame, seek, {flush:'sync'})
onBeforeUnmount(resetFrames)
function send(action:string, data:Record<string,unknown>={}) {
  emit('change', {action, item_id:props.item.id, ...data})
}
function decide(decision:string) {
  if (!frameReady.value || props.busy) return
  const info = '第 ' + frame.value + ' 帧' + (track.value ? ' · 轨迹 ' + track.value : '')
  send('decide', {decision,version_id:latest.value?.id,comment: info + '　' + comment.value})
}
function detach() {
  if (window.confirm('解除项目关联并撤销共享？个人分析文件会保留。')) send('detach')
}
</script>

<template>
  <article class="deck vstack">
    <div class="row apart">
      <div class="stretch">
        <h3>{{ item.title }}</h3>
        <p>{{ item.owner }} · {{ item.task_id.slice(0,8) }} · {{ item.group || '未分组' }} {{ item.sample }}</p>
        <p v-if="item.conditions">{{ item.conditions }}</p>
      </div>
      <span class="tag">{{ latest ? labels[latest.status] : item.state==='completed' ? '分析完成' :
        item.state==='failed' ? '分析失败' : '分析中' }}</span>
      <button @click="show=!show" :aria-expanded="show">{{ show ? '收起' : reviewer ? '开始复核' : '查看详情' }}</button>
    </div>
    <template v-if="show">
      <div class="row separate">
        <RouterLink v-if="item.mine" to="/cellTracking" class="click" @click="history.selectRecord(item.task_id)">打开原分析</RouterLink>
        <template v-if="item.export && item.state==='completed'">
          <a class="click" :href="'/api/export/'+item.task_id+'/'">导出 CSV</a>
          <a class="click" :href="'/api/export-task-data/'+item.task_id+'/'">导出任务包</a>
        </template>
        <button v-if="item.mine && !project.archived && !latest" :disabled="busy" @click="detach">解除关联</button>
      </div>
      <template v-if="item.state==='completed'">
        <div class="grid2">
          <label>原视频<video controls preload="metadata" @error="videoUnavailable=true" :src="'/api/original-video/'+item.task_id+'/'" @loadedmetadata="($event.target as HTMLVideoElement).playbackRate=0.5"/></label>
          <label>标注视频<video controls preload="metadata" @error="videoUnavailable=true" :src="'/api/video/'+item.task_id+'/'" @loadedmetadata="($event.target as HTMLVideoElement).playbackRate=0.5"/></label>
        </div>
        <p v-if="videoUnavailable" class="warning">部分视频无法播放，请展开“逐帧核对”查看分析帧，或检查视频文件和浏览器格式支持。</p>
        <details :open="reviewer || videoUnavailable" @toggle="opened=($event.target as HTMLDetailsElement).open">
          <summary>逐帧核对</summary>
          <div class="row">
            <button :disabled="frame<=1 || !Number.isSafeInteger(frame)" @click="frame--">上一帧</button>
            <input type="number" min="1" aria-label="帧号" style="width:95px" v-model.number="frame"/>
            <button :disabled="!Number.isSafeInteger(frame) || frame<1" @click="frame++">下一帧</button>
          </div>
          <div class="frame-stage" :aria-busy="!frameReady && !missing">
            <div ref="stage" class="frame-picture"></div>
            <span v-if="missing" role="alert">无法读取该帧，请检查帧号或访问权限。 <button @click="seek">重试</button></span>
            <span v-else-if="!frameReady" role="status">正在载入第 {{ frame }} 帧{{ verifiedFrame ? '，当前显示第 ' + verifiedFrame + ' 帧' : '' }}</span>
          </div>
        </details>
        <div v-if="reviewer && !project.archived" class="vstack separate">
          <h3>复核第 {{ latest?.number }} 版</h3>
          <div class="row"><span>第 {{ frame }} 帧</span><input v-model.trim="track" placeholder="轨迹编号（可选）" maxlength="50"/></div>
          <textarea v-model.trim="comment" maxlength="900" placeholder="复核意见，退回时请说明原因"/>
          <div class="row">
            <button class="primary" :disabled="busy || !frameReady" @click="decide('approved')">通过</button>
            <button :disabled="busy || !frameReady || !comment" @click="decide('returned')">退回修改</button>
          </div>
        </div>
        <div v-if="item.mine && project.archived && item.grants.length" class="row separate">
          <button v-for="g in item.grants" :key="g.member" :disabled="busy"
            @click="send('grant', {member:g.member, mode:'none'})">撤销 {{ g.member }} 的共享</button>
        </div>
        <template v-if="item.mine && !project.archived">
          <p v-if="!others.length">添加其他项目成员后，可单独授权查看、导出或指定复核人。</p>
          <div v-else class="vstack separate">
            <div class="row">
              <select aria-label="选择成员" v-model="member"><option value="">选择成员</option>
                <option v-for="m in others" :key="m">{{ m }}</option></select>
              <select aria-label="授权方式" v-model="mode">
                <option value="view">仅查看</option><option value="export">查看与导出</option><option value="none">撤销共享</option>
              </select>
              <button :disabled="busy || !member" @click="send('grant',{member,mode})">更新授权</button>
            </div>
            <p>共享权限与复核待办独立。复核人处理完待办后，临时查看权限自动结束。</p>
            <div v-if="item.grants.length" class="row"><span class="tag" v-for="g in item.grants" :key="g.member">{{ g.member }} · {{ g.export ? '查看与导出' : '查看' }}</span></div>
            <div v-if="!latest || latest.status==='returned'" class="row">
              <input class="stretch" v-model.trim="note" maxlength="500" placeholder="本版说明，提交后该任务将受保护"/>
              <button class="primary" :disabled="busy || !member" @click="send('submit',{member,note})">提交给{{ member || '所选成员' }}复核</button>
            </div>
          </div>
        </template>
        <div class="separate" v-for="v in item.versions" :key="v.id">
          <div class="row apart"><h3>第 {{ v.number }} 版 · {{ labels[v.status] }}</h3><small>{{ dateText(v.submitted) }}</small></div>
          <p>{{ v.snapshot.author }} 提交给 {{ v.reviewer }} · {{ v.snapshot.video }} · {{ v.snapshot.model }}</p>
          <p>分析参数 {{ Object.entries(v.snapshot.parameters).map(([key,val]) => key+' '+(val ?? '未记录')).join(' · ') || '未记录' }}</p>
          <p v-if="v.snapshot.note">提交说明　{{ v.snapshot.note }}</p>
          <p v-if="v.comment">复核意见　{{ v.comment }}</p>
        </div>
      </template>
    </template>
  </article>
</template>

<style scoped>
.frame-stage { position:relative; margin-top:12px; height:52vh; }
.frame-picture, .frame-picture :deep(img) { display:block; width:100%; height:100%; object-fit:contain; }
.frame-stage span { position:absolute; top:50%; left:50%; transform:translate(-50%,-50%); width:max-content; max-width:100%; }
.frame-stage [role=status] { top:8px; transform:translateX(-50%); background:#101827e0; color:white; border-radius:6px; padding:4px 10px; font-size:13px; }
</style>
