import axios from 'axios'

export interface WorkspaceEvent { actor: string; action: string; time: string }
export interface Project {
  id: number
  name: string
  purpose: string
  mine: boolean
  owner: string
  archived: boolean
  groups: {id: number; name: string}[]
}
export interface Submission {
  id: number
  number: number
  reviewer: string
  status: 'pending'|'approved'|'returned'
  snapshot: {model:string; video:string; author:string; note:string; parameters:Record<string, unknown>}
  submitted: string
  comment: string
  decided?: string
}
export interface Item {
  id:number
  task_id:string
  title:string
  group:string
  sample:string
  conditions:string
  state:string
  owner:string
  mine:boolean
  export:boolean
  versions:Submission[]
  grants:{member:string; export:boolean}[]
}
export interface Details extends Project {
  members: string[]
  available: {task_id: string; task_name: string}[]
  items: Item[]
  logs: WorkspaceEvent[]
}

export function errorText(error: unknown) {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data
    if (error.response?.status === 404) return '未找到可访问的记录，请确认账号、成员或项目后重试。'
    const message = data?.detail ?? data?.error ?? data?.[0]
    if (typeof message === 'string') return message
  }
  return '请求失败，请检查网络连接并刷新。'
}
export function dateText(value: string) {
  return new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
}
