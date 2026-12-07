<script setup>
import { onMounted, ref } from 'vue'
import { api, getErrorMessage } from '@/services/api'

const users = ref([])
const error = ref('')

async function loadUsers() {
  error.value = ''
  try {
    const { data } = await api.get('/users')
    users.value = data
  } catch (requestError) {
    error.value = getErrorMessage(requestError)
  }
}

onMounted(loadUsers)
</script>

<template>
  <section>
    <h1>Users</h1>
    <p
      v-if="error"
      class="error"
    >
      {{ error }}
    </p>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Role</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="user in users"
            :key="user.id"
          >
            <td>{{ user.full_name }}</td>
            <td>{{ user.email }}</td>
            <td>{{ user.role }}</td>
            <td>{{ user.is_active ? 'Active' : 'Inactive' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.table-wrap {
  overflow: auto;
}

table {
  width: 100%;
  border-collapse: collapse;
  background: #111827;
}

th,
td {
  text-align: left;
  padding: 14px;
  border-bottom: 1px solid #334155;
}

.error {
  color: #f87171;
}
</style>
