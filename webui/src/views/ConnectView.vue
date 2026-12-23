<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'

import CodeSnippet from '@/components/CodeSnippet.vue'
import ApiClients from '@/components/connect/ApiClients.vue'
import AppTokens from '@/components/connect/AppTokens.vue'
import DriveMount from '@/components/connect/DriveMount.vue'
import SplitView from '@/components/SplitView.vue'
import { useIntegration } from '@/composables/useIntegration'
import { agentGuides } from '@/docs/agentGuides'

const route = useRoute()
const { info, error, fetchInfo } = useIntegration()

const guides = computed(() => (info.value ? agentGuides(info.value) : []))
const groups = computed(() => [
  { title: 'Agents', topics: guides.value },
  { title: 'Files', topics: [{ id: 'drive', title: 'Mount kits as a drive' }] },
  {
    title: 'Access',
    topics: [
      { id: 'tokens', title: 'App tokens' },
      { id: 'api', title: 'REST API' },
    ],
  },
])

const topic = computed(() => String(route.params.topic || guides.value[0]?.id))
const guide = computed(() => guides.value.find((g) => g.id === topic.value))

onMounted(fetchInfo)
</script>

<template>
  <SplitView :open="!!route.params.topic" :back="{ name: 'connect' }">
    <template #list>
      <v-list aria-label="What to connect">
        <template v-for="group in groups" :key="group.title">
          <v-list-subheader>{{ group.title }}</v-list-subheader>
          <v-list-item
            v-for="t in group.topics"
            :key="t.id"
            :title="t.title"
            :to="{ name: 'connect', params: { topic: t.id } }"
            :active="t.id === topic"
            color="primary"
          />
        </template>
      </v-list>
    </template>

    <v-alert v-if="error" type="error" :text="error" />
    <div v-if="info" class="topic">
      <DriveMount v-if="topic === 'drive'" :origin="info.server_origin" />
      <AppTokens v-else-if="topic === 'tokens'" />
      <ApiClients v-else-if="topic === 'api'" :info="info" />
      <template v-else-if="guide">
        <h1>Connect {{ guide.title }}</h1>
        <section
          v-for="(step, index) in guide.steps"
          :key="index"
          :class="step.title ? 'mt-5' : 'mt-3'"
        >
          <h2 v-if="step.title">{{ step.title }}</h2>
          <p>{{ step.text }}</p>
          <CodeSnippet
            v-for="snippet in step.snippets"
            :key="snippet.code"
            v-bind="snippet"
          />
        </section>
      </template>
    </div>
  </SplitView>
</template>

<style scoped>
.topic {
  max-width: 760px;
}
</style>
