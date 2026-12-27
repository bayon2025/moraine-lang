<script setup>
import { onMounted, ref } from 'vue'
const rows = ref([])
const id = ref(1), value = ref(0), label = ref('')
const editing = ref(false), busy = ref(false), message = ref('')
const after = ref(0), more = ref(false)
async function request(path, method = 'GET', data) {
  const options = { method, credentials: 'omit' }
  if (data !== undefined) {
    options.headers = { 'Content-Type': 'application/json' }
    options.body = JSON.stringify(data)
  }
  const res = await fetch('/api' + path, options)
  if (!res.ok) {
    const labels = { 400: '输入无效', 403: '操作被拒绝', 404: '记录不存在', 409: '编号已存在', 503: '服务暂时不可用', 502: '后端未启动或响应异常', 504: '后端超时' }
    throw new Error(labels[res.status] || `请求失败 (${res.status})`)
  }
  return res.json()
}
async function run(action) {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try { await action() } catch (error) { message.value = error.message }
  finally { busy.value = false }
}
async function load(cursor = 0) {
  const result = await request(cursor ? `/records?after=${cursor}` : '/records')
  if (!Array.isArray(result)) throw new Error('列表响应异常')
  rows.value = result
  after.value = cursor
  more.value = result.length === 4
}
function startEdit(row) {
  id.value = row.id; value.value = row.value; label.value = row.label
  editing.value = true; message.value = ''
}
function reset() {
  editing.value = false; id.value = 1; value.value = 0; label.value = ''
}
function save() {
  return run(async () => {
    const payload = { value: value.value, label: label.value }
    if (editing.value) await request(`/records/${id.value}`, 'PUT', payload)
    else await request('/records', 'POST', { id: id.value, ...payload })
    reset(); await load(); message.value = '已保存'
  })
}
async function remove(row) {
  if (!confirm(`删除记录 ${row.id}？`)) return
  await run(async () => { await request(`/records/${row.id}`, 'DELETE'); if (editing.value && id.value === row.id) reset(); await load(); message.value = '已删除' })
}
onMounted(() => run(() => load()))
</script>
<template>
  <main>
    <header><div class="brand">MORAINE <span>× VUE 3</span></div><h1>记录管理</h1><p>一个真正连接 Moraine REST 与 SQLite 的本机开发示例。</p></header>
    <section class="panel">
      <h2>{{ editing ? '编辑记录' : '新增记录' }}</h2>
      <form @submit.prevent="save">
        <label>编号<input v-model.number="id" type="number" min="1" max="1000000" required :disabled="editing || busy"></label>
        <label>数值<input v-model.number="value" type="number" min="-2147483648" max="2147483647" required :disabled="busy"></label>
        <label class="wide">名称<input v-model="label" maxlength="256" required :disabled="busy" placeholder="请输入文字"></label>
        <div class="actions"><button type="submit" :disabled="busy">{{ editing ? '保存修改' : '添加记录' }}</button><button class="secondary" type="button" @click="reset" :disabled="busy">清空</button></div>
      </form>
      <p class="message" role="status">{{ message }}</p>
    </section>
    <section class="panel">
      <div class="title-row"><h2>记录列表</h2><button class="secondary" :disabled="busy" @click="run(() => load())">刷新</button></div>
      <table><thead><tr><th>编号</th><th>名称</th><th>数值</th><th>操作</th></tr></thead><tbody>
        <tr v-for="row in rows" :key="row.id"><td>{{ row.id }}</td><td>{{ row.label }}</td><td>{{ row.value }}</td><td class="row-actions"><button class="secondary" :disabled="busy" @click="startEdit(row)">编辑</button><button class="danger" :disabled="busy" @click="remove(row)">删除</button></td></tr>
        <tr v-if="rows.length === 0"><td colspan="4" class="empty">暂无记录</td></tr>
      </tbody></table>
      <div class="pagination"><button class="secondary" :disabled="busy || after === 0" @click="run(() => load())">第一页</button><button class="secondary" :disabled="busy || !more" @click="run(() => load(rows[rows.length-1].id))">下一页</button></div>
    </section>
    <footer>开发模式 · 仅 127.0.0.1 可用 · 未提供生产登录或部署能力</footer>
  </main>
</template>
